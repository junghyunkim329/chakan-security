"""Raw CSV and ZIP member policy: final newline is a terminator, blank record is invalid."""
import hashlib
import json
from zipfile import ZipFile

import pytest

from IDPS.tests.test_native_cli import native_binary, native_policy, native_run, HEADER, ROWS


def run_payload(tmp_path, binary, policy, payload, zipped):
    source = tmp_path/('source.zip' if zipped else 'source.csv')
    extra = ()
    if zipped:
        with ZipFile(source, 'w') as archive: archive.writestr('test.csv', payload)
        extra = ('--member', 'test.csv')
    else: source.write_bytes(payload)
    out = tmp_path/'result'
    result = native_run(binary, policy, source, out, *extra)
    return result, json.loads((out/'manifest.json').read_text())


@pytest.mark.parametrize('zipped', [False, True])
@pytest.mark.parametrize('terminator', ['', '\n', '\r\n'])
def test_final_record_terminator_is_not_a_blank_record(native_binary, native_policy, tmp_path, zipped, terminator):
    payload = (HEADER + ROWS.rstrip('\n') + terminator).encode()
    result, manifest = run_payload(tmp_path, native_binary, native_policy, payload, zipped)
    assert result.returncode == 0, result.stderr
    assert manifest['status'] == 'complete' and manifest['source']['rows'] == 4
    assert manifest['source']['member_sha256'] == hashlib.sha256(payload).hexdigest()


@pytest.mark.parametrize('zipped', [False, True])
@pytest.mark.parametrize('blank', ['\n', '\r\n', '\n\n'])
def test_extra_trailing_blank_record_fails_with_source_location(native_binary, native_policy, tmp_path, zipped, blank):
    result, manifest = run_payload(tmp_path, native_binary, native_policy, (HEADER+ROWS+blank).encode(), zipped)
    assert result.returncode == 2 and manifest['status'] == 'failed'
    assert 'line 6: blank CSV record' in result.stderr
    assert manifest['source']['error'] == 'blank CSV record'
    assert manifest['source']['error_line'] == 6 and manifest['source']['rows'] == 4


@pytest.mark.parametrize('zipped', [False, True])
def test_interior_blank_record_is_not_silently_skipped(native_binary, native_policy, tmp_path, zipped):
    first, rest = ROWS.split('\n', 1)
    result, manifest = run_payload(tmp_path, native_binary, native_policy,
        (HEADER+first+'\n\n'+rest).encode(), zipped)
    assert result.returncode == 2 and manifest['status'] == 'failed'
    assert manifest['source']['error'] == 'blank CSV record'
    assert manifest['source']['error_line'] == 3 and manifest['source']['rows'] == 1
