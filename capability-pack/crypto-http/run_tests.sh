#!/bin/sh
# Host tests + freestanding compile audit. Lightweight: 4 small gcc runs.
set -e
cd "$(dirname "$0")"
gcc -O2 -Wall -Wextra -std=c17 -o /tmp/aios_test_crypto test_crypto.c crypto.c
/tmp/aios_test_crypto
gcc -O2 -Wall -Wextra -std=c17 -o /tmp/aios_test_httpd test_httpd.c httpd.c
/tmp/aios_test_httpd
CFLAGS="-ffreestanding -fno-pic -fno-pie -mno-red-zone -fno-stack-protector -O2 -Wall -Wextra -std=c17 -nostdlib -fno-builtin"
gcc $CFLAGS -c crypto.c -o /tmp/aios_crypto.o
gcc $CFLAGS -c httpd.c -o /tmp/aios_httpd.o
gcc $CFLAGS -I../../src -I. -c httpd_os_glue.c -o /tmp/aios_glue.o
echo "freestanding compile OK; undefined symbols:"
echo " crypto.o:"; nm -u /tmp/aios_crypto.o || true
echo " httpd.o (tcp_* only expected):"; nm -u /tmp/aios_httpd.o
echo "ALL OK"
