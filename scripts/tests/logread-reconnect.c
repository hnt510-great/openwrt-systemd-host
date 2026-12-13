// SPDX-License-Identifier: LGPL-2.1-only
/* Exercise failure completion and the pipe lifecycle without a live daemon. */
#include <assert.h>
#include <errno.h>
#include <fcntl.h>

#define main logread_program_main
#include "logread.c"
#undef main

volatile sig_atomic_t uloop_cancelled;
static int freed_streams;

const char *ubus_strerror(int error)
{
	return "test error";
}

int uloop_timeout_cancel(struct uloop_timeout *timeout)
{
	timeout->pending = false;
	return 0;
}

void ustream_free(struct ustream *stream)
{
	assert(stream == &log_stream.stream);
	assert(fcntl(log_stream.fd.fd, F_GETFD) >= 0);
	freed_streams++;
}

int main(void)
{
	int fds[2];

	log_follow = 1;
	reply_timeout.pending = true;
	logread_complete_cb(NULL, UBUS_STATUS_NOT_FOUND);
	assert(!reply_timeout.pending && uloop_cancelled);
	assert(read_status == UBUS_STATUS_NOT_FOUND);

	uloop_cancelled = false;
	read_status = 0;
	got_stream = true;
	logread_complete_cb(NULL, 0);
	assert(!uloop_cancelled && read_status == 0);

	got_stream = false;
	logread_complete_cb(NULL, 0);
	assert(uloop_cancelled && read_status == UBUS_STATUS_NO_DATA);

	uloop_cancelled = false;
	logread_reply_timeout(NULL);
	assert(uloop_cancelled && read_status == UBUS_STATUS_TIMEOUT);

	assert(pipe(fds) == 0);
	log_stream.fd.fd = fds[0];
	log_stream_open = true;
	logread_fd_close();
	assert(!log_stream_open && freed_streams == 1);
	assert(fcntl(fds[0], F_GETFD) < 0 && errno == EBADF);
	logread_fd_close();
	assert(freed_streams == 1);
	close(fds[1]);
	puts("forwarder request failure, timeout and reconnect cleanup passed");
}
