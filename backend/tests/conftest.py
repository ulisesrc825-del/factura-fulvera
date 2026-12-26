import os
import shutil
import tempfile
from pathlib import Path

_tmp = Path(tempfile.mkdtemp(prefix="fulvera-test-"))
os.environ["ENV"] = "test"
os.environ["DATABASE_URL"] = f"sqlite+aiosqlite:///{(_tmp / 'test.db').as_posix()}"
os.environ["LOCAL_STORAGE_DIR"] = str(_tmp / "storage")
os.environ["QUEUE_MODE"] = "inline"
os.environ["PAC_PROVIDER"] = "sandbox"
os.environ["SANDBOX_CANCEL_DELAY_SECONDS"] = "0"
os.environ["AUTO_EMAIL_ON_STAMP"] = "false"

import pytest  # noqa: E402


def pytest_sessionfinish(session, exitstatus):
    shutil.rmtree(_tmp, ignore_errors=True)


@pytest.fixture(scope="session")
def anyio_backend():
    return "asyncio"
