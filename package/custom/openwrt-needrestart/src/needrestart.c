// SPDX-License-Identifier: GPL-2.0-only
#include "needrestart.h"
#include <sys/file.h>

#ifdef NEEDRESTART_TEST
const char *test_root = "";
#endif

static int ensure_runtime(void)
{
	struct stat st;

	if (mkdir(path(RUNTIME), 0700) && errno != EEXIST)
		return -1;
	if (lstat(path(RUNTIME), &st) || !S_ISDIR(st.st_mode) || (st.st_mode & 0077) ||
	    st.st_uid != geteuid()) {
		errno = EPERM;
		return -1;
	}
	return 0;
}

static int atomic_json(const char *name, json_object *o)
{
	char tmp[PATH_MAX];
	const char *data = json_object_to_json_string_ext(o, JSON_C_TO_STRING_PLAIN);

	snprintf(tmp, sizeof(tmp), "%s/.report.XXXXXX", path(RUNTIME));
	int fd = mkostemp(tmp, O_CLOEXEC);

	if (fd < 0)
		return -1;
	size_t total = strlen(data), n = 0;
	int ret = -1;

	if (total >= MAX_BYTES) {
		errno = EFBIG;
		goto out;
	}

	while (n < total) {
		ssize_t r = write(fd, data + n, total - n);

		if (r < 0 && errno == EINTR)
			continue;
		if (r <= 0)
			goto out;
		n += r;
	}
	if (!fsync(fd) && !rename(tmp, path(name)))
		ret = 0;
out:
	close(fd);
	unlink(tmp);
	return ret;
}

static int lock_file(const char *p, int op, int seconds, bool create)
{
	int fd = open(path(p), O_CLOEXEC | O_NOFOLLOW | (create ? O_RDWR | O_CREAT : O_RDONLY),
		      0600);
	int64_t end = millis() + seconds * 1000;

	if (fd < 0)
		return -1;
	while (flock(fd, op | LOCK_NB)) {
		if ((errno != EAGAIN && errno != EWOULDBLOCK && errno != EINTR) ||
		    millis() >= end) {
			close(fd);
			return -1;
		}
		usleep(50000);
	}
	return fd;
}

static void save_error(const char *message)
{
	json_object *o = json_object_new_object();

	string(o, "error", message);
	number(o, "timestamp", time(NULL));
	atomic_json(RUNTIME "/error.json", o);
	json_object_put(o);
}

int main(int argc, char **argv)
{
	bool cached = false, json = false, worker = false, queue = false;

	for (int i = 1; i < argc; i++) {
#ifdef NEEDRESTART_TEST
		if (!strcmp(argv[i], "--test-root") && i + 1 < argc) {
			test_root = argv[++i];
			continue;
		}
#endif
		if (!strcmp(argv[i], "--cached"))
			cached = true;
		else if (!strcmp(argv[i], "--json"))
			json = true;
		else if (!strcmp(argv[i], "--worker"))
			worker = true;
		else if (!strcmp(argv[i], "--queue"))
			queue = true;
		else {
			fprintf(stderr, "Usage: needrestart [--json] [--cached]\n");
			return 1;
		}
	}
	if (geteuid() != 0 && !*test_root) {
		fprintf(stderr, "Run needrestart as root\n");
		return 1;
	}
	if (!*test_root && access("/run/systemd/system", F_OK)) {
		fprintf(stderr, "needrestart requires a native-systemd boot\n");
		return 1;
	}
	if (ensure_runtime()) {
		perror("needrestart runtime");
		return 1;
	}
	if (queue) {
		int request_lock = lock_file(RUNTIME "/request.lock", LOCK_EX, 2, true);

		if (request_lock < 0)
			return 1;
		json_object *o = json_object_new_object();

		number(o, "requested", time(NULL));
		int result = atomic_json(RUNTIME "/pending", o);

		json_object_put(o);
		close(request_lock);
		if (result)
			return 1;
		static char *const args[] = {"/usr/bin/systemctl", "--no-block", "start",
					     "openwrt-needrestart.path", NULL};
		char *data = command(millis() + 3000, 0, args, 2000);

		if (!data) {
			save_error(
				"Unable to activate the restart report worker; inspect openwrt-needrestart.path");
			return 1;
		}
		free(data);
		return 0;
	}
	json_object *r = NULL;

	if (cached) {
		r = read_json(path(RUNTIME "/report.json"));
		if (!r || json_object_get_int(get(r, "schema_version")) != 1 ||
		    strcmp(str(r, "scope"), "host")) {
			fprintf(stderr,
				"No report available; run needrestart or queue a scan in LuCI\n");
			if (r)
				json_object_put(r);
			return 1;
		}
		char *boot = read_file(path("/proc/sys/kernel/random/boot_id"), 128);

		if (boot)
			boot[strcspn(boot, "\n")] = 0;
		if (!boot || !*boot || strcmp(boot, str(r, "boot_id"))) {
			json_object_object_del(r, "checks");
			json_object_object_add(r, "complete", json_object_new_boolean(false));
			string(r, "scan_status", "stale");
		}
		free(boot);
	} else {
		int lock = lock_file(RUNTIME "/scan.lock", LOCK_EX, worker ? 30 : 2, true);

		if (lock < 0) {
			fprintf(stderr, "Another restart scan is active\n");
			return 1;
		}
		struct stat request = {}, now;
		bool requested = !stat(path(RUNTIME "/pending"), &request);
		/* Kernel APK policy finishes after ordinary commit hooks. Holding a
		 * shared APK lock keeps the entire bounded scan transaction-consistent.
		 */
		int apk = lock_file("/lib/apk/db/lock", LOCK_SH, worker ? 60 : 2, true);

		if (apk < 0) {
			fprintf(stderr,
				"APK transaction is busy or its lock is unavailable; scan deferred\n");
			save_error(
				"APK transaction is busy or its lock is unavailable; scan deferred");
			close(lock);
			return 1;
		}
		json_object *active = json_object_new_object();

		number(active, "started", time(NULL));
		number(active, "pid", getpid());
		number(active, "start_time", start_time(getpid()));
		atomic_json(RUNTIME "/running", active);
		json_object_put(active);
		r = scan();
		if (!r || atomic_json(RUNTIME "/report.json", r)) {
			perror("Saving restart report");
			save_error("Unable to save restart report");
			close(apk);
			close(lock);
			unlink(path(RUNTIME "/running"));
			json_object_put(r);
			return 1;
		}
		/* Queue replacement is serialized by the hook's rename. Retain a new
		 * request for PathExists to rerun after this oneshot exits.
		 */
		int request_lock = lock_file(RUNTIME "/request.lock", LOCK_EX, 2, true);

		if (request_lock >= 0) {
			if (requested && !stat(path(RUNTIME "/pending"), &now) &&
			    same_file(&request, &now) &&
			    !json_object_get_boolean(get(r, "changed_during_scan")))
				unlink(path(RUNTIME "/pending"));
			close(request_lock);
		}
		unlink(path(RUNTIME "/running"));
		unlink(path(RUNTIME "/error.json"));
		close(apk);
		close(lock);
	}
	if (json)
		puts(json_object_to_json_string_ext(r, JSON_C_TO_STRING_PLAIN));
	else
		print_text(r);
	int result = json_object_get_boolean(get(r, "complete")) ? 0 : 2;

	json_object_put(r);
	/* A valid partial report is a successful reporting job, not a reason for
	 * systemd's path activation to retry continuously.
	 */
	return worker ? 0 : result;
}
