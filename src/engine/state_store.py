"""Investigation state persistence for durability and resume (SPEC-001 §7.1)."""

import asyncio
from pathlib import Path
from typing import Protocol, runtime_checkable

from src.schemas.investigation import InvestigationState


@runtime_checkable
class StateStore(Protocol):
    """Persistence interface for InvestigationState checkpoints."""

    async def save(self, state: InvestigationState) -> None:
        """Persist or update an investigation state snapshot."""
        ...

    async def get(self, investigation_id: str) -> InvestigationState | None:
        """Retrieve an investigation state by ID, or None if not found."""
        ...

    async def list_all(self) -> list[InvestigationState]:
        """List all stored investigation states."""
        ...

    async def list_by_incident(self, incident_id: str) -> list[InvestigationState]:
        """List all investigations associated with a specific incident."""
        ...


class InMemoryStateStore:
    """Thread/async-safe in-memory state store."""

    def __init__(self) -> None:
        self._lock = asyncio.Lock()
        self._items: dict[str, InvestigationState] = {}

    async def save(self, state: InvestigationState) -> None:
        async with self._lock:
            self._items[state.investigation_id] = state.model_copy(deep=True)

    async def get(self, investigation_id: str) -> InvestigationState | None:
        async with self._lock:
            item = self._items.get(investigation_id)
            return item.model_copy(deep=True) if item is not None else None

    async def list_all(self) -> list[InvestigationState]:
        async with self._lock:
            return [s.model_copy(deep=True) for s in self._items.values()]

    async def list_by_incident(self, incident_id: str) -> list[InvestigationState]:
        async with self._lock:
            return [
                s.model_copy(deep=True)
                for s in self._items.values()
                if s.incident.incident_id == incident_id
            ]


class FileCheckpointStateStore:
    """JSON file-backed state store for durable recovery across restarts."""

    def __init__(self, directory: Path) -> None:
        self._dir = directory
        self._dir.mkdir(parents=True, exist_ok=True)
        self._lock = asyncio.Lock()

    def _path_for(self, investigation_id: str) -> Path:
        safe_id = "".join(c if c.isalnum() or c in "-_" else "_" for c in investigation_id)
        return self._dir / f"{safe_id}.json"

    async def save(self, state: InvestigationState) -> None:
        path = self._path_for(state.investigation_id)
        payload = state.model_dump_json(indent=2)
        async with self._lock:
            await asyncio.to_thread(path.write_text, payload, "utf-8")

    async def get(self, investigation_id: str) -> InvestigationState | None:
        path = self._path_for(investigation_id)
        async with self._lock:
            if not path.exists():
                return None
            raw = await asyncio.to_thread(path.read_text, "utf-8")
            return InvestigationState.model_validate_json(raw)

    async def list_all(self) -> list[InvestigationState]:
        async with self._lock:
            files = sorted(self._dir.glob("*.json"))
            results: list[InvestigationState] = []
            for file_path in files:
                raw = await asyncio.to_thread(file_path.read_text, "utf-8")
                results.append(InvestigationState.model_validate_json(raw))
            return results

    async def list_by_incident(self, incident_id: str) -> list[InvestigationState]:
        all_items = await self.list_all()
        return [s for s in all_items if s.incident.incident_id == incident_id]
