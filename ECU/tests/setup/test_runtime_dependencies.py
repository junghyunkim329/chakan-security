"""Configure real root CMake with controlled, isolated dependency availability."""
from pathlib import Path
import shutil
import subprocess

import pytest

ROOT = Path(__file__).resolve().parents[3]


def source_without_runtime(tmp_path, *, boost=False):
    source = tmp_path / 'source'
    source.mkdir()
    shutil.copyfile(ROOT / 'CMakeLists.txt', source / 'CMakeLists.txt')
    for name in ('ECU', 'IDPS', 'config', 'tools'):
        (source / name).symlink_to(ROOT / name, target_is_directory=True)
    third_party = source / 'third_party'
    third_party.mkdir()
    if boost:
        (third_party / 'boost-root').symlink_to(ROOT / 'third_party/boost-root', target_is_directory=True)
    return source


@pytest.mark.parametrize('boost,missing', [(False, 'Boost'), (True, 'vsomeip3')])
def test_strict_configure_rejects_missing_runtime(tmp_path, boost, missing):
    source = source_without_runtime(tmp_path, boost=boost)
    result = subprocess.run(['cmake', '-S', str(source), '-B', str(tmp_path / 'build'),
                             '-DSIL_REQUIRE_RUNTIME_DEPS=ON'], capture_output=True, text=True)
    assert result.returncode != 0, result.stdout + result.stderr
    assert missing.lower() in (result.stdout + result.stderr).lower()


def test_reduced_configure_discloses_excluded_runtime(tmp_path):
    source = source_without_runtime(tmp_path)
    result = subprocess.run(['cmake', '-S', str(source), '-B', str(tmp_path / 'build-reduced-unit'),
                             '-DSIL_REQUIRE_RUNTIME_DEPS=OFF'], capture_output=True, text=True)
    assert result.returncode == 0, result.stdout + result.stderr
    assert 'REDUCED UNIT BUILD' in result.stdout + result.stderr
    targets = subprocess.run(['cmake', '--build', str(tmp_path / 'build-reduced-unit'),
                              '--target', 'help'], capture_output=True, text=True, check=True).stdout
    assert 'test_codec' in targets
    for name in ('execution_manager', 'test_manifest', 'vehicle_gateway',
                 'body_control_client', 'vehicle_state_consumer'):
        assert name not in targets
