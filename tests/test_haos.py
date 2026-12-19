"""Exercise the same provider folder a local Home Assistant app loads."""

import asyncio
import tomllib
from contextlib import aclosing
from pathlib import Path
from zipfile import ZipFile

import yaml
from music_assistant_models.enums import MediaType

from music_assistant.models.media_capabilities import AudioSourceMixin
from music_assistant.models.player_provider import PlayerProvider
from music_assistant.testing import full_mass_context
from scripts.package_haos import APP, ROOT, package
from streamblend.constants import SILENCE
from tests import DOMAIN


def extract_app(tmp_path: Path) -> Path:
    """Build and unpack a clean install in the same layout as the local apps share."""
    archive = tmp_path / "test.zip"
    package(archive)
    with ZipFile(archive) as bundle:
        assert bundle.testzip() is None
        assert all(
            name.startswith(f"{APP}/") and "__pycache__" not in name for name in bundle.namelist()
        )
        bundle.extractall(tmp_path / "local_apps")
    return tmp_path / "local_apps" / APP


def test_haos_package(tmp_path: Path) -> None:
    """Check packaging, the server pin and isolation from the normal HA app."""
    app = extract_app(tmp_path)
    config = yaml.safe_load((app / "config.yaml").read_text())
    project = tomllib.loads((ROOT / "pyproject.toml").read_text())
    assert config["slug"] == APP
    assert config["version"] == project["project"]["version"]
    assert config["boot"] == "manual"
    assert config["map"] == ["media:ro"]
    assert config["supervisor_api_tcp"] is False
    assert not config.get("full_access")
    assert not config.get("privileged")
    assert config["webui"] == "http://[HOST]:[PORT:8095]"
    dockerfile = (app / "Dockerfile").read_text()
    assert "PYTHONDEVMODE=1" in dockerfile
    assert "COPY streamblend/ /opt/test-providers/streamblend/" in dockerfile
    assert 'CMD ["--dev-providers-dir", "/opt/test-providers"]' in dockerfile
    assert (app / DOMAIN / "translations" / "de.json").is_file()
    assert (app / DOMAIN / "manifest.json").is_file()


async def test_packaged_provider(tmp_path: Path) -> None:
    """Boot MA with only the packaged provider folder and add StreamBlend."""
    app = await asyncio.to_thread(extract_app, tmp_path)
    async with full_mass_context(tmp_path, dev_providers_paths=(app,)) as mass:
        step = await mass.config.setup_provider(DOMAIN)
        assert step.result
        loaded = mass.get_provider(step.result["instance_id"])
        assert isinstance(loaded, PlayerProvider)
        assert isinstance(loaded, AudioSourceMixin)
        await loaded.discover_players()
        for index in (1, 2):
            channel = loaded.get_protocol(f"{loaded.instance_id}_ch_{index}")
            assert channel is not None
            assert channel.player is not None
            assert mass.player_queues.get(channel.player.player_id)
        (source,) = await loaded.get_audio_sources()
        assert source.name == "StreamBlend Mix Output"
        details = await loaded.get_stream_details(source.item_id, MediaType.AUDIO_SOURCE)
        async with aclosing(loaded.get_audio_stream(details)) as stream:
            assert await anext(stream) == SILENCE
