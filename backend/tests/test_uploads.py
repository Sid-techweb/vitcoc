import asyncio
import io

import pytest
from starlette.datastructures import UploadFile

from backend.uploads import UploadTooLarge, read_limited


def test_read_limited_accepts_data_at_limit():
    file = UploadFile(filename="small.bin", file=io.BytesIO(b"1234"))
    assert asyncio.run(read_limited(file, 4)) == b"1234"


def test_read_limited_rejects_data_over_limit():
    file = UploadFile(filename="large.bin", file=io.BytesIO(b"12345"))
    with pytest.raises(UploadTooLarge):
        asyncio.run(read_limited(file, 4))
