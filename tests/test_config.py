from pathlib import Path

import pytest

from slsk_search.config import CONFIG_TEMPLATE, Config, initialise_home, load_config, parse_config, set_username


def test_template_parses_to_defaults(tmp_path):
    assert parse_config(tmp_path, CONFIG_TEMPLATE) == Config(home=tmp_path)


def test_parse_config_converts_paths_and_formats(tmp_path):
    config = parse_config(tmp_path, 'downloads_dir = "~/x"\nshared_dirs = ["~/a"]\nformats = [".FLAC", "mp3"]\n')

    assert config.downloads_dir == Path("~/x").expanduser()
    assert config.shared_dirs == (Path("~/a").expanduser(),)
    assert config.formats == ("flac", "mp3")


def test_parse_config_rejects_unknown_keys(tmp_path):
    with pytest.raises(ValueError, match="Unknown config keys: colour"):
        parse_config(tmp_path, 'colour = "blue"\n')


def test_load_config_without_file_uses_defaults(tmp_path):
    assert load_config(tmp_path) == Config(home=tmp_path)


def test_initialise_home_keeps_existing_config(tmp_path):
    path = initialise_home(tmp_path)
    path.write_text('username = "kept"\n')

    initialise_home(tmp_path)

    assert load_config(tmp_path).username == "kept"
    assert (tmp_path / "logs").is_dir()


@pytest.mark.parametrize("initial", [CONFIG_TEMPLATE, 'formats = ["flac"]\n'])
def test_set_username(tmp_path, initial):
    path = tmp_path / "config.toml"
    path.write_text(initial)

    set_username(path, 'dj "quoted"')

    assert load_config(tmp_path).username == 'dj "quoted"'
