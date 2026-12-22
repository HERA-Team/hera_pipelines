#! /usr/bin/env python
"""Writes a tar archive of the files listed on stdin, one per line, to stdout: python tar_files.py <n_readers> < list | gzip > archive.tar.gz

Plain tar reads one file at a time, and on Lustre spends most of its time waiting for them. Here n_readers threads read the
files into the page cache just ahead of the archive being written: at most 2 * n_readers files ahead, so that a night's
worth of files larger than the job's memory doesn't push out the ones still to be written."""
import sys
import tarfile
from collections import deque
from concurrent.futures import ThreadPoolExecutor


def read(name):
    with open(name, 'rb') as f:
        while f.read(2**24):
            pass


def main():
    n_readers = int(sys.argv[1])
    names = sys.stdin.read().splitlines()
    to_read, ahead = iter(names), deque()
    with ThreadPoolExecutor(n_readers) as pool, tarfile.open(fileobj=sys.stdout.buffer, mode='w|', format=tarfile.GNU_FORMAT) as tar:
        for name in names:
            while len(ahead) < 2 * n_readers and (upcoming := next(to_read, None)) is not None:
                ahead.append(pool.submit(read, upcoming))
            ahead.popleft().result()
            tar.add(name, recursive=False)


if __name__ == '__main__':
    main()
