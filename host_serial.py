#!/usr/bin/env python3
import argparse
import os
import sys
import time
import tty
import termios
import select


def open_pty(path: str):
    fd = os.open(path, os.O_RDWR | os.O_NONBLOCK)
    # Set raw mode for the PTY (though for PTY speed is ignored)
    attrs = termios.tcgetattr(fd)
    tty.setraw(fd)
    termios.tcsetattr(fd, termios.TCSANOW, attrs)
    return fd


def main():
    parser = argparse.ArgumentParser(description="Talk to xv6 over QEMU PTY serial")
    parser.add_argument("pty", help="PTY device path, e.g. /dev/pts/5")
    parser.add_argument("--hello", action="store_true", help="Send 'Hello from ubuntu' repeatedly every 1s")
    args = parser.parse_args()

    pty_path = args.pty
    if not os.path.exists(pty_path):
        print(f"PTY not found: {pty_path}")
        sys.exit(1)

    fd = open_pty(pty_path)
    print(f"Opened {pty_path}. Press Ctrl-C to exit.")

    # Send once per requirement
    msg = b"Hello from ubuntu\n"
    try:
        os.write(fd, msg)
    except BlockingIOError:
        pass

    last_hello = time.time()
    buf = bytearray()
    try:
        while True:
            # Optional: periodic send if --hello
            if args.hello and (time.time() - last_hello) >= 1.0:
                try:
                    os.write(fd, msg)
                except BlockingIOError:
                    pass
                last_hello = time.time()

            rlist, _, _ = select.select([fd], [], [], 0.2)
            if fd in rlist:
                try:
                    data = os.read(fd, 4096)
                except BlockingIOError:
                    data = b""
                if not data:
                    continue
                buf.extend(data)
                # Print line by line
                while True:
                    nl = buf.find(b"\n")
                    if nl == -1:
                        break
                    line = buf[:nl + 1]
                    del buf[:nl + 1]
                    # Decode permissively
                    try:
                        sys.stdout.write(line.decode("utf-8", errors="replace"))
                    except Exception:
                        sys.stdout.buffer.write(line)
                    sys.stdout.flush()
    except KeyboardInterrupt:
        pass
    finally:
        os.close(fd)


if __name__ == "__main__":
    main()


