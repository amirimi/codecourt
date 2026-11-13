import os
import subprocess
import sys

import pytest

from curator.adapters.store import FileStore, ObjectCorrupt, StoreLocked, WriterLock
from curator.domain.contracts import GitAnswer


def test_a_second_put_of_the_same_bytes_writes_nothing(tmp_path):
    store = FileStore(tmp_path)
    first = store.put_object(b"payload")
    path = store.object_path(first)
    stamp = path.stat().st_mtime_ns
    assert store.put_object(b"payload") == first
    assert path.stat().st_mtime_ns == stamp


def test_a_changed_byte_in_a_stored_object_is_refused(tmp_path):
    store = FileStore(tmp_path)
    sha = store.put_object(b"payload")
    store.object_path(sha).write_bytes(b"pAyload")
    with pytest.raises(ObjectCorrupt):
        store.get_object(sha)


def test_a_job_interrupted_before_its_rename_leaves_no_result_and_the_rerun_commits_one(tmp_path):
    store = FileStore(tmp_path)
    path = store.job_path("run1", "abc")
    path.parent.mkdir(parents=True)
    (path.parent / f".{path.name}.{os.getpid()}.tmp").write_text("{\"partial\"")
    assert store.find_job("abc") is None
    store.commit_job("run2", "abc", "{\"done\": true}")
    assert store.find_job("abc") == "{\"done\": true}"


def test_the_git_journal_replays_to_the_same_answers_in_a_fresh_store(tmp_path):
    FileStore(tmp_path).record_git("psf/requests", GitAnswer(operation="parents", arguments=("a",), answer=["b"], object_sha256=None))
    replayed = FileStore(tmp_path).git_answer("psf/requests", "parents", ("a",))
    assert replayed is not None and replayed.answer == ["b"]


def test_a_second_writer_is_refused(tmp_path):
    holder = subprocess.Popen(
        [sys.executable, "-c", f"import fcntl,time; h=open({str(tmp_path / 'lock')!r},'w'); fcntl.flock(h, fcntl.LOCK_EX); print('held', flush=True); time.sleep(5)"],
        stdout=subprocess.PIPE,
        text=True,
    )
    assert holder.stdout is not None and holder.stdout.readline().strip() == "held"
    try:
        with pytest.raises(StoreLocked):
            with WriterLock(tmp_path):
                pass
    finally:
        holder.kill()
