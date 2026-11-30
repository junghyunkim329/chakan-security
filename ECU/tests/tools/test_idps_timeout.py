"""CLI rejects unsafe timeout settings before interface or ownership setup."""
from pathlib import Path
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[3]


@pytest.mark.parametrize('value', ['0', '-1', '20001', '18446744073709551615'])
def test_gateway_rejects_out_of_range_timeout_before_network(value):
    result = subprocess.run([str(ROOT/'build/vehicle_gateway'), '--iface', 'unowned',
        '--idps-timeout-us', value], capture_output=True, text=True, timeout=2)
    assert result.returncode == 2
    assert '1..20000 us' in result.stderr


def test_integration_runner_rejects_excessive_timeout_before_root_setup():
    result = subprocess.run([sys.executable, '-I', str(ROOT/'ECU/tests/integration/idps_can.py'),
        '--decision-timeout-us', '20001'], capture_output=True, text=True, timeout=2)
    assert result.returncode == 2
    assert '1..20000 us' in result.stderr
