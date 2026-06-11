import io
import tempfile
import threading
from pathlib import Path

from PIL import Image

from xdl.store import SQLiteStore


def make_jpeg(color, size=(64, 64)):
    buf = io.BytesIO()
    Image.new("RGB", size, color).save(buf, format="JPEG")
    return buf.getvalue()


tmp = Path(tempfile.mkdtemp())
db = tmp / "g.db"
store = SQLiteStore(db)
store.upsert_user("u1", "user1", "User One")

N = 25
for i in range(N):
    store.save_raw(
        user_id="u1",
        tweet_id=str(1000 + i),
        filename=f"img_{i}.jpg",
        media_type="photo",
        url=f"http://x/{i}",
        data=make_jpeg((i * 5 % 255, 100, 200)),
    )

# baseline: no thumbs
media = store.list_media_with_thumbs("u1")
assert all(m["has_thumb"] == 0 for m in media), "should start with no thumbs"
print(f"seeded {len(media)} photos, has_thumb all 0")

# track threads that opened connections + verify they get closed
from xdl.commands.thumbs import cmd_thumbs
from click.testing import CliRunner

# Point cmd_thumbs at our db by passing it as the DB argument.
runner = CliRunner()
result = runner.invoke(cmd_thumbs, [str(db), "--workers", "0"], catch_exceptions=False)
print("--- cmd_thumbs (--workers 0) output ---")
print(result.output.strip())
assert result.exit_code == 0, f"exit={result.exit_code}"

# verify thumbnails generated
store2 = SQLiteStore(db)
media2 = store2.list_media_with_thumbs("u1")
n_thumb = sum(m["has_thumb"] for m in media2)
print(f"thumbnails present: {n_thumb}/{len(media2)}")
assert n_thumb == N, f"expected {N} thumbs, got {n_thumb}"

# verify thumb blobs are valid JPEGs
blob = store2.get_thumb_blob("u1", "img_0.jpg")
assert blob and blob[:2] == b"\xff\xd8", "thumb should be a JPEG"
im = Image.open(io.BytesIO(blob))
print(f"thumb img_0 size={im.size} format={im.format}")

# run again — should be up-to-date (no work)
result2 = runner.invoke(cmd_thumbs, [str(db)], catch_exceptions=False)
print("--- cmd_thumbs (rerun) ---")
print(result2.output.strip())
assert "up-to-date" in result2.output

# --- connection leak check: close_all closes registered conns ---
s3 = SQLiteStore(db)
results = {}


def worker(i):
    s3.get_media_blob("u1", "img_0.jpg")  # opens a per-thread conn
    results[i] = threading.get_ident()


ts = [threading.Thread(target=worker, args=(i,)) for i in range(5)]
for t in ts:
    t.start()
for t in ts:
    t.join()
n_open = len(s3._all_conns)
print(f"registered conns after 5 worker threads (+main setup): {n_open}")
assert n_open >= 5
s3.close_all()
assert len(s3._all_conns) == 0, "close_all should clear registry"
# store still usable afterwards (reopens lazily)
again = s3.get_media_blob("u1", "img_0.jpg")
assert again, "store should still work after close_all"
print("close_all OK; store usable afterwards; registry reopened size=", len(s3._all_conns))

print("\nALL THUMBS TESTS PASSED")
