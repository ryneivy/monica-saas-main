"""NarrativeEngine — checks triggers and executes story beats."""

from __future__ import annotations

import asyncio
from datetime import datetime
from pathlib import Path

import yaml
from loguru import logger

from ..db.repository import Repository
from .models import Beat, FragmentDef, NarrativeScript, TriggeredBeat


class NarrativeEngine:
    def __init__(
        self,
        repo: Repository,
        provider,
        *,
        fragments_path: str = "~/.monica/fragments",
        image_model: str = "",
    ):
        self.repo = repo
        self.provider = provider
        self.fragments_path = Path(fragments_path).expanduser()
        self.image_model = image_model
        self._script: NarrativeScript | None = None
        self._pending_directive: str | None = None
        self.log = logger  # overridden by MonicaLoop for per-user logging

    def load_script(self, script_path: Path | None = None) -> None:
        """Load a narrative script from YAML."""
        if script_path is None:
            script_path = Path(__file__).parent / "scripts" / "canvas.yaml"
        with open(script_path, encoding="utf-8") as f:
            data = yaml.safe_load(f)
        self._script = NarrativeScript(**data)
        self.log.info(f"[Narrative] Loaded script: {self._script.name} ({len(self._script.beats)} beats)")

    @property
    def pending_directive(self) -> str | None:
        """Get and consume the pending narrative directive."""
        d = self._pending_directive
        self._pending_directive = None
        return d

    async def check_triggers(self, user_message: str) -> bool:
        """Check if the current beat should trigger. Returns True if triggered."""
        if not self._script:
            return False

        state = await self.repo.get_narrative_state()

        # All beats triggered already
        if state.current_beat >= len(self._script.beats):
            return False

        beat = self._script.beats[state.current_beat]
        relationship = await self.repo.get_relationship()

        # Check thresholds
        for dim, threshold in beat.thresholds.items():
            value = getattr(relationship, dim, 0)
            if value < threshold:
                self.log.debug(
                    f"[Narrative] Beat '{beat.id}' threshold not met: "
                    f"{dim}={value:.1f} < {threshold}"
                )
                return False

        # Check keywords
        msg_lower = user_message.lower()
        keyword_hit = any(kw in msg_lower for kw in beat.keywords)
        if not keyword_hit:
            self.log.debug(f"[Narrative] Beat '{beat.id}' no keyword match in: {user_message!r}")
            return False

        # Trigger!
        self.log.info(f"[Narrative] Triggering beat: {beat.id} (phase: {beat.phase})")

        # Set directive for next turn
        self._pending_directive = beat.directive

        # Drop fragments (async, non-blocking)
        asyncio.create_task(self._drop_fragments(beat))

        # Update state
        state.current_beat += 1
        state.triggered_beats.append(
            TriggeredBeat(beat_id=beat.id, triggered_at=datetime.now().isoformat())
        )
        state.updated_at = datetime.now()
        await self.repo.update_narrative_state(state)

        return True

    async def _drop_fragments(self, beat: Beat) -> None:
        """Write fragment files to disk."""
        self.fragments_path.mkdir(parents=True, exist_ok=True)

        for frag in beat.fragments:
            try:
                if frag.type == "text" and frag.content:
                    await self._drop_text_fragment(frag)
                elif frag.type == "image" and frag.prompt:
                    await self._drop_image_fragment(frag)
            except Exception as e:
                self.log.error(f"[Narrative] Failed to drop fragment {frag.filename}: {e}")

    async def _drop_text_fragment(self, frag: FragmentDef) -> None:
        """Write a text fragment to disk."""
        path = self.fragments_path / frag.filename
        path.write_text(frag.content, encoding="utf-8")
        self.log.info(f"[Narrative] Dropped text fragment: {path}")

    async def _drop_image_fragment(self, frag: FragmentDef) -> None:
        """Generate an image via API and save to disk."""
        if not self.image_model:
            self.log.warning(f"[Narrative] No image model configured, skipping: {frag.filename}")
            # Write a placeholder text file instead
            placeholder_path = self.fragments_path / frag.filename.replace(".png", ".txt")
            placeholder_path.write_text(
                f"[Image placeholder]\nPrompt: {frag.prompt}\n\n"
                f"Configure image_model in narrative config to generate actual images.",
                encoding="utf-8",
            )
            return

        try:
            response = await self.provider.chat(
                messages=[{"role": "user", "content": frag.prompt}],
                model=self.image_model,
                max_tokens=1,
                image_generation=True,
            )
            # If provider returns image data, save it
            if hasattr(response, "image_data") and response.image_data:
                import base64
                path = self.fragments_path / frag.filename
                path.write_bytes(base64.b64decode(response.image_data))
                self.log.info(f"[Narrative] Generated image fragment: {path}")
            else:
                self.log.warning(f"[Narrative] Image generation returned no data for: {frag.filename}")
        except Exception as e:
            logger.error(f"[Narrative] Image generation failed: {e}")
            # Fallback: write prompt as text
            fallback_path = self.fragments_path / frag.filename.replace(".png", "_prompt.txt")
            fallback_path.write_text(f"[Image prompt]\n{frag.prompt}", encoding="utf-8")

    async def get_progress(self) -> dict:
        """Get narrative progress for debug display."""
        state = await self.repo.get_narrative_state()
        total = len(self._script.beats) if self._script else 0
        triggered = len(state.triggered_beats)

        result = {
            "script": state.script_name,
            "progress": f"{triggered}/{total}",
            "triggered": [tb.beat_id for tb in state.triggered_beats],
        }

        if self._script and state.current_beat < total:
            next_beat = self._script.beats[state.current_beat]
            result["next_beat"] = next_beat.id
            result["next_thresholds"] = next_beat.thresholds
            result["next_keywords"] = next_beat.keywords

        return result
