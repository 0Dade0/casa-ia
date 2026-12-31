import pathlib

import custom_components
import pytest

custom_components.__path__ = [str(pathlib.Path(__file__).parents[1] / "custom_components")]


# il Bluetooth simulato del pacchetto di prova non serve qui
@pytest.fixture(name="mock_bluetooth_adapters")
def _senza_bluetooth():
    yield


@pytest.fixture(autouse=True)
def _custom(enable_custom_integrations):
    yield
