"""Bidirectional sync between `<workflows_dir>/<key>.yaml` and SQLite."""

from __future__ import annotations

import asyncio
import errno
import hashlib
import logging
import os
import secrets
import stat
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

import yaml

from kaban.config import ConfigError
from kaban.identity import ActorClaim
from kaban.logs import KABAN_LOGGER
from kaban.models import Board, InvalidValue, check_board_key, check_board_name
from kaban.workflow import Workflow, parse_workflow, workflow_data

if TYPE_CHECKING:
    from kaban.board_service import BoardService

POLL_INTERVAL_SECONDS = 1.0
MAX_WORKFLOW_BYTES = 1_048_576
DEFAULT_SYNC_ACTOR = "owner"

logger = logging.getLogger(KABAN_LOGGER)


class _DuplicateYamlKeyError(yaml.YAMLError):
    """A YAML mapping repeats a key."""


class _StrictYamlLoader(yaml.SafeLoader):
    """SafeLoader that rejects duplicate mapping keys."""


def _construct_strict_mapping(
    loader: _StrictYamlLoader, node: yaml.MappingNode, deep: bool = False
) -> dict[Any, Any]:
    mapping: dict[Any, Any] = {}
    for key_node, value_node in node.value:
        key = loader.construct_object(key_node, deep=deep)
        try:
            already_present = key in mapping
        except TypeError:
            raise yaml.YAMLError("YAML mapping key is not hashable") from None
        if already_present:
            raise _DuplicateYamlKeyError(f"repeated YAML key {key!r}")
        mapping[key] = loader.construct_object(value_node, deep=deep)
    return mapping


_StrictYamlLoader.add_constructor(
    yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _construct_strict_mapping
)


@dataclass(frozen=True)
class _FileStamp:
    mtime_ns: int
    size: int
    sha256: str


@dataclass(frozen=True)
class _BadFileStamp:
    mtime_ns: int
    size: int
    signature: str


def check_workflows_dir(
    workflows_dir: Path, data_dir: Path, web_dir: Path | None = None
) -> None:
    """Validate `workflows_dir`, refusing files and overlaps; create if missing."""
    if os.path.lexists(workflows_dir) and not workflows_dir.is_dir():
        raise ConfigError(f"KABAN_WORKFLOWS_DIR {workflows_dir} is not a folder")
    resolved = workflows_dir.resolve()
    data_resolved = data_dir.resolve()
    if resolved.is_relative_to(data_resolved) or data_resolved.is_relative_to(resolved):
        raise ConfigError(
            f"KABAN_WORKFLOWS_DIR {workflows_dir} and KABAN_DATA_DIR {data_dir} overlap"
        )
    if web_dir is not None:
        web_resolved = web_dir.resolve()
        if resolved.is_relative_to(web_resolved) or web_resolved.is_relative_to(
            resolved
        ):
            raise ConfigError(
                f"KABAN_WORKFLOWS_DIR {workflows_dir} and KABAN_WEB_DIR "
                f"{web_dir} overlap"
            )
    try:
        workflows_dir.mkdir(parents=True, exist_ok=True)
        os.listdir(workflows_dir)
    except OSError as error:
        raise ConfigError(
            f"KABAN_WORKFLOWS_DIR {workflows_dir} cannot be used "
            f"({error.strerror or error})"
        ) from None


def dump_board_yaml(board_key: str, board_name: str, workflow: Workflow) -> str:
    """Render a board's display name (if distinct) and workflow as UTF-8 YAML."""
    doc: dict[str, Any] = {}
    if board_name != board_key:
        doc["name"] = board_name
    doc.update(workflow_data(workflow))
    return yaml.safe_dump(doc, sort_keys=False, allow_unicode=True)


def parse_board_yaml(key: str, raw: bytes) -> tuple[str | None, Workflow]:
    """Validate `key` and parse YAML into `(explicit_name, workflow)`."""
    check_board_key(key)
    text = raw.decode("utf-8")
    loaded = yaml.load(text, Loader=_StrictYamlLoader)
    if loaded is None:
        raise InvalidValue("workflow YAML file is empty")
    if not isinstance(loaded, dict) or not all(
        isinstance(field, str) for field in loaded
    ):
        raise InvalidValue("workflow YAML root must be a mapping with string keys")
    explicit_name: str | None = None
    if "name" in loaded:
        explicit_name = check_board_name(loaded["name"])
    workflow_mapping = {k: v for k, v in loaded.items() if k != "name"}
    workflow = parse_workflow(workflow_mapping)
    return explicit_name, workflow


def _read_yaml_bytes(path: Path) -> tuple[bytes, os.stat_result]:
    descriptor = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
    try:
        st = os.fstat(descriptor)
        if not stat.S_ISREG(st.st_mode):
            raise OSError(errno.EINVAL, "not a regular file")
        if st.st_size > MAX_WORKFLOW_BYTES:
            raise ValueError(f"file is larger than {MAX_WORKFLOW_BYTES} bytes")
        chunks: list[bytes] = []
        total = 0
        while chunk := os.read(descriptor, 65536):
            total += len(chunk)
            if total > MAX_WORKFLOW_BYTES:
                raise ValueError(f"file is larger than {MAX_WORKFLOW_BYTES} bytes")
            chunks.append(chunk)
        return b"".join(chunks), st
    finally:
        os.close(descriptor)


def _sync_owner_claim(workflow: Workflow) -> ActorClaim:
    """Pick an actor accepted as `owner` under `workflow`."""
    owner_name = (
        DEFAULT_SYNC_ACTOR
        if DEFAULT_SYNC_ACTOR in workflow.owners
        else (workflow.owners[0] if workflow.owners else DEFAULT_SYNC_ACTOR)
    )
    return ActorClaim(proven=owner_name, declared=owner_name)


class WorkflowSync:
    """File-backed `<key>.yaml` workflow sync with live polling and write-back."""

    def __init__(
        self, workflows_dir: Path, poll_interval: float = POLL_INTERVAL_SECONDS
    ) -> None:
        if poll_interval <= 0:
            raise ValueError("poll_interval must be positive")
        self._workflows_dir = workflows_dir
        self._poll_interval = poll_interval
        self._tracked: dict[str, _FileStamp] = {}
        self._bad_files: dict[str, _BadFileStamp] = {}
        self._sync_lock = asyncio.Lock()

    @property
    def workflows_dir(self) -> Path:
        return self._workflows_dir

    @property
    def poll_interval(self) -> float:
        return self._poll_interval

    def write_board(self, board: Board, workflow: Workflow) -> None:
        """Atomically write `<key>.yaml` and record its stamp so watch skips it."""
        self._workflows_dir.mkdir(parents=True, exist_ok=True)
        raw = dump_board_yaml(board.key, board.name, workflow).encode("utf-8")
        sha256 = hashlib.sha256(raw).hexdigest()
        target = self._workflows_dir / f"{board.key}.yaml"
        tmp_path = (
            self._workflows_dir
            / f".{board.key}.yaml.tmp.{os.getpid()}.{secrets.token_hex(6)}"
        )
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
        descriptor = os.open(tmp_path, flags, 0o644)
        try:
            try:
                view = memoryview(raw)
                while view:
                    written = os.write(descriptor, view)
                    view = view[written:]
                os.fsync(descriptor)
            finally:
                os.close(descriptor)
            os.replace(tmp_path, target)
        except BaseException:
            tmp_path.unlink(missing_ok=True)
            raise
        st = os.stat(target)
        self._tracked[board.key] = _FileStamp(
            mtime_ns=st.st_mtime_ns,
            size=st.st_size,
            sha256=sha256,
        )
        self._bad_files.pop(target.name, None)

    def remove_board(self, key: str) -> None:
        """Remove `<key>.yaml` and clear any tracked state for `key`."""
        target = self._workflows_dir / f"{key}.yaml"
        self._tracked.pop(key, None)
        self._bad_files.pop(target.name, None)
        target.unlink(missing_ok=True)

    async def sync_startup(self, service: BoardService) -> None:
        """Sync all `<key>.yaml` files into `service` and bootstrap missing files."""
        async with self._sync_lock:
            scanned = self._scan_yaml_files()
            for key, path, st in scanned:
                await self._sync_scanned_file(service, key, path, st)

            # Bootstrap any active DB boards that do not yet have a `<key>.yaml` file.
            # Existing files (even invalid ones) are never overwritten.
            for board in service.list_boards():
                target = self._workflows_dir / f"{board.key}.yaml"
                if os.path.lexists(target):
                    continue
                workflow = service.get_workflow(board.key)
                self.write_board(board, workflow)
                logger.info(
                    "workflow_sync: bootstrapped %s from existing board %s",
                    target.name,
                    board.key,
                )

    async def sync_once(self, service: BoardService) -> None:
        """Run one poll pass: apply changed/new files and warn once if one vanished."""
        async with self._sync_lock:
            scanned = self._scan_yaml_files()
            seen_filenames = {path.name for _, path, _ in scanned}
            for bad_name in list(self._bad_files):
                if bad_name not in seen_filenames:
                    self._bad_files.pop(bad_name, None)

            seen_keys = {key for key, _, _ in scanned}
            for tracked_key in list(self._tracked):
                if tracked_key not in seen_keys:
                    self._tracked.pop(tracked_key, None)
                    logger.warning(
                        "workflow_sync: %s.yaml disappeared from %s; keeping board %s",
                        tracked_key,
                        self._workflows_dir,
                        tracked_key,
                    )

            for key, path, st in scanned:
                await self._sync_scanned_file(service, key, path, st)

    async def watch_loop(
        self, service: BoardService, poll_interval: float | None = None
    ) -> None:
        """Poll `workflows_dir` periodically until cancelled."""
        interval = self._poll_interval if poll_interval is None else poll_interval
        if interval <= 0:
            raise ValueError("poll_interval must be positive")
        while True:
            await asyncio.sleep(interval)
            try:
                await self.sync_once(service)
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("workflow_sync: unexpected error during watch poll")

    def _scan_yaml_files(self) -> list[tuple[str, Path, os.stat_result]]:
        entries: list[tuple[str, Path, os.stat_result]] = []
        try:
            with os.scandir(self._workflows_dir) as iterator:
                for entry in iterator:
                    name = entry.name
                    if name.startswith(".") or name.endswith((".tmp", "~")):
                        continue
                    if not name.endswith(".yaml"):
                        continue
                    path = self._workflows_dir / name
                    try:
                        st = path.stat()
                    except OSError:
                        continue
                    if not stat.S_ISREG(st.st_mode):
                        continue
                    entries.append((path.stem, path, st))
        except OSError as error:
            logger.error(
                "workflow_sync: cannot scan workflows directory %s: %s",
                self._workflows_dir,
                error.strerror or error,
            )
            return []
        entries.sort(key=lambda item: item[0])
        return entries

    async def _sync_scanned_file(
        self, service: BoardService, key: str, path: Path, st: os.stat_result
    ) -> None:
        tracked = self._tracked.get(key)
        if (
            tracked is not None
            and tracked.mtime_ns == st.st_mtime_ns
            and tracked.size == st.st_size
        ):
            return

        bad = self._bad_files.get(path.name)
        if (
            bad is not None
            and bad.mtime_ns == st.st_mtime_ns
            and bad.size == st.st_size
        ):
            return

        try:
            raw, read_st = _read_yaml_bytes(path)
        except FileNotFoundError:
            return
        except (OSError, ValueError) as error:
            signature = f"read:{error}"
            if bad is None or bad.signature != signature:
                logger.error("workflow_sync: cannot read %s: %s", path.name, error)
            self._bad_files[path.name] = _BadFileStamp(
                mtime_ns=st.st_mtime_ns, size=st.st_size, signature=signature
            )
            return

        sha256 = hashlib.sha256(raw).hexdigest()
        if tracked is not None and tracked.sha256 == sha256:
            self._tracked[key] = _FileStamp(
                mtime_ns=read_st.st_mtime_ns,
                size=read_st.st_size,
                sha256=sha256,
            )
            self._bad_files.pop(path.name, None)
            return

        if bad is not None and bad.signature == sha256:
            self._bad_files[path.name] = _BadFileStamp(
                mtime_ns=read_st.st_mtime_ns,
                size=read_st.st_size,
                signature=sha256,
            )
            return

        try:
            explicit_name, parsed_workflow = parse_board_yaml(key, raw)
        except (
            InvalidValue,
            UnicodeDecodeError,
            yaml.YAMLError,
            RecursionError,
            ValueError,
        ) as error:
            logger.error("workflow_sync: invalid %s: %s", path.name, error)
            self._bad_files[path.name] = _BadFileStamp(
                mtime_ns=read_st.st_mtime_ns,
                size=read_st.st_size,
                signature=sha256,
            )
            return

        await self._apply_parsed(
            service,
            key=key,
            path=path,
            read_st=read_st,
            sha256=sha256,
            explicit_name=explicit_name,
            parsed_workflow=parsed_workflow,
        )

    async def _apply_parsed(
        self,
        service: BoardService,
        *,
        key: str,
        path: Path,
        read_st: os.stat_result,
        sha256: str,
        explicit_name: str | None,
        parsed_workflow: Workflow,
    ) -> None:
        from kaban.board_service import (
            LanesInUseError,
            NotFoundError,
            ServiceError,
        )

        # Re-check whether an API write-back updated this board while another
        # file operation was awaiting.
        latest = self._tracked.get(key)
        if latest is not None and latest.sha256 == sha256:
            self._bad_files.pop(path.name, None)
            return

        existing: Board | None
        try:
            existing = service.get_board(key)
        except NotFoundError:
            existing = None

        renamed = False
        try:
            if existing is None:
                actor = ActorClaim(
                    proven=DEFAULT_SYNC_ACTOR, declared=DEFAULT_SYNC_ACTOR
                )
                await service.create_board(
                    key,
                    explicit_name if explicit_name is not None else key,
                    parsed_workflow,
                    actor=actor,
                    write_back=False,
                )
                logger.info("workflow_sync: created board %s from %s", key, path.name)
            else:
                existing_workflow = service.get_workflow(key)
                actor = _sync_owner_claim(existing_workflow)
                if explicit_name is not None and explicit_name != existing.name:
                    await service.rename_board(
                        key, explicit_name, actor, write_back=False
                    )
                    renamed = True
                    logger.info(
                        "workflow_sync: renamed board %s to %r from %s",
                        key,
                        explicit_name,
                        path.name,
                    )
                if parsed_workflow != existing_workflow:
                    await service.replace_workflow(
                        key, parsed_workflow, actor, write_back=False
                    )
                    logger.info(
                        "workflow_sync: updated workflow for board %s from %s",
                        key,
                        path.name,
                    )
        except NotFoundError:
            # The board was deleted concurrently while syncing; skip if file is gone.
            if not path.exists():
                return
            logger.error(
                "workflow_sync: board %s disappeared during sync of %s",
                key,
                path.name,
            )
            self._bad_files[path.name] = _BadFileStamp(
                mtime_ns=read_st.st_mtime_ns,
                size=read_st.st_size,
                signature=sha256,
            )
            return
        except LanesInUseError as error:
            if renamed:
                # A rename succeeded before replace_workflow failed; clear tracked
                # stamp so reverting the file restores the old board name too.
                self._tracked.pop(key, None)
            logger.error(
                "workflow_sync: cannot update board %s from %s (lanes in use: %s): %s",
                key,
                path.name,
                ", ".join(error.lanes),
                error,
            )
            self._bad_files[path.name] = _BadFileStamp(
                mtime_ns=read_st.st_mtime_ns,
                size=read_st.st_size,
                signature=sha256,
            )
            return
        except ServiceError as error:
            if renamed:
                self._tracked.pop(key, None)
            logger.error(
                "workflow_sync: cannot apply %s for board %s: %s",
                path.name,
                key,
                error,
            )
            self._bad_files[path.name] = _BadFileStamp(
                mtime_ns=read_st.st_mtime_ns,
                size=read_st.st_size,
                signature=sha256,
            )
            return

        self._tracked[key] = _FileStamp(
            mtime_ns=read_st.st_mtime_ns,
            size=read_st.st_size,
            sha256=sha256,
        )
        self._bad_files.pop(path.name, None)
