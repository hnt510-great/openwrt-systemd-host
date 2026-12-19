// SPDX-License-Identifier: GPL-2.0-only
#include "needrestart.h"
#include <grp.h>
#include <linux/openat2.h>
#include <poll.h>
#include <pwd.h>
#include <signal.h>
#include <sys/syscall.h>
#include <sys/wait.h>

int64_t millis(void)
{
	struct timespec t;

	clock_gettime(CLOCK_MONOTONIC, &t);
	return (int64_t)t.tv_sec * 1000 + t.tv_nsec / 1000000;
}

json_object *get(json_object *o, const char *key)
{
	json_object *v = NULL;

	if (o && json_object_is_type(o, json_type_object))
		json_object_object_get_ex(o, key, &v);
	return v;
}

size_t length(json_object *o)
{
	return o && json_object_is_type(o, json_type_array) ? json_object_array_length(o) : 0;
}

const char *str(json_object *o, const char *key)
{
	json_object *v = get(o, key);

	return v && json_object_is_type(v, json_type_string) ? json_object_get_string(v) : "";
}

void string(json_object *o, const char *key, const char *s)
{
	json_object_object_add(o, key, json_object_new_string(s ? s : ""));
}

void number(json_object *o, const char *key, int64_t n)
{
	json_object_object_add(o, key, json_object_new_int64(n));
}

const char *path(const char *name)
{
#ifdef NEEDRESTART_TEST
	static char buffers[8][PATH_MAX];
	static unsigned int n;
	char *p = buffers[n++ % 8];

	if (snprintf(p, PATH_MAX, "%s%s", test_root, name) >= PATH_MAX) {
		fprintf(stderr, "Path too long\n");
		exit(1);
	}
	return p;
#else
	return name;
#endif
}

static char *read_fd(int fd, size_t limit)
{
	char *data = malloc(limit + 1);
	size_t n = 0;
	ssize_t r;

	if (!data)
		return NULL;
	while (n < limit) {
		r = read(fd, data + n, limit - n);
		if (r < 0 && errno == EINTR)
			continue;
		if (r < 0) {
			free(data);
			return NULL;
		}
		if (!r) {
			/* All inputs here are text. Never silently accept a truncated prefix. */
			if (memchr(data, 0, n)) {
				free(data);
				errno = EINVAL;
				return NULL;
			}
			data[n] = 0;
			return data;
		}
		n += r;
	}
	free(data);
	errno = EFBIG;
	return NULL;
}

char *read_file(const char *p, size_t limit)
{
	int fd = open(p, O_RDONLY | O_CLOEXEC | O_NONBLOCK);
	char *s;

	if (fd < 0)
		return NULL;
	s = read_fd(fd, limit);
	close(fd);
	return s;
}

json_object *read_json_limit(const char *p, size_t limit)
{
	char *s = read_file(p, limit);
	json_object *o = NULL;

	if (s) {
		struct json_tokener *tok = json_tokener_new();

		if (tok) {
			json_tokener_set_flags(tok,
					       JSON_TOKENER_STRICT | JSON_TOKENER_VALIDATE_UTF8);
			o = json_tokener_parse_ex(tok, s, strlen(s) + 1);
			json_tokener_free(tok);
		}
		free(s);
	}
	return o;
}

json_object *read_json(const char *p)
{
	return read_json_limit(p, MAX_BYTES);
}

/* Fixed argv and clean environment. Drop supplementary groups before exec. */
char *command(int64_t deadline, uid_t uid, char *const argv[], int timeout)
{
	struct passwd *pw = getpwuid(uid);
	char home[PATH_MAX + 6], user[256], runtime[80];
	char *const env[] = {
		"PATH=/usr/sbin:/usr/bin:/sbin:/bin", "LC_ALL=C", home, user, runtime, NULL};
	int fds[2], status = 0;
	char *output;
	size_t n = 0;
	pid_t pid, done = 0;
	int64_t end = millis() + timeout;

	if (!pw || end > deadline)
		end = deadline;
	if (!pw || millis() >= end || pipe2(fds, O_CLOEXEC | O_NONBLOCK))
		return NULL;
	snprintf(home, sizeof(home), "HOME=%s", pw->pw_dir);
	snprintf(user, sizeof(user), "USER=%s", pw->pw_name);
	if (uid)
		snprintf(runtime, sizeof(runtime), "XDG_RUNTIME_DIR=/run/user/%u", uid);
	else
		snprintf(runtime, sizeof(runtime), "XDG_RUNTIME_DIR=/run");
	pid = fork();
	if (!pid) {
		int nullfd;

		setpgid(0, 0);
		fcntl(fds[1], F_SETFL, 0);
		dup2(fds[1], STDOUT_FILENO);
		nullfd = open("/dev/null", O_RDWR);
		if (nullfd < 0)
			_exit(126);
		dup2(nullfd, STDIN_FILENO);
		dup2(nullfd, STDERR_FILENO);
		close(nullfd);
		close(fds[0]);
		close(fds[1]);
		if (geteuid() == 0 &&
		    (setgroups(0, NULL) || setresgid(pw->pw_gid, pw->pw_gid, pw->pw_gid) ||
		     setresuid(uid, uid, uid)))
			_exit(126);
		execve(argv[0], argv, env);
		_exit(127);
	}
	close(fds[1]);
	if (pid < 0) {
		close(fds[0]);
		return NULL;
	}
	setpgid(pid, pid);
	output = malloc(MAX_BYTES + 1);
	while (output && millis() < end && n < MAX_BYTES) {
		ssize_t r = read(fds[0], output + n, MAX_BYTES - n);

		if (r > 0) {
			n += r;
			continue;
		}
		if (r == 0 && done)
			break;
		if (r < 0 && errno != EAGAIN && errno != EINTR)
			break;
		if (!done)
			done = waitpid(pid, &status, WNOHANG);
		struct pollfd p = {.fd = fds[0], .events = POLLIN};

		poll(&p, 1, 20);
	}
	close(fds[0]);
	if (!done)
		done = waitpid(pid, &status, WNOHANG);
	if (done <= 0 || n == MAX_BYTES || millis() >= end || !WIFEXITED(status) ||
	    WEXITSTATUS(status)) {
		kill(-pid, SIGKILL);
		if (done <= 0)
			while (waitpid(pid, &status, 0) < 0 && errno == EINTR)
				;
		free(output);
		return NULL;
	}
	if (output)
		output[n] = 0;
	return output;
}

char *proc_read(pid_t pid, const char *file, size_t max)
{
	char p[128];

	snprintf(p, sizeof(p), "/proc/%d/%s", pid, file);
	return read_file(path(p), max);
}

uint64_t start_time(pid_t pid)
{
	char *data = proc_read(pid, "stat", 8192), *p, *save, *word;
	uint64_t result = 0;
	int field = 3;

	if (!data)
		return 0;
	p = strrchr(data, ')');
	if (p)
		for (word = strtok_r(p + 1, " ", &save); word;
		     word = strtok_r(NULL, " ", &save), field++)
			if (field == 22) {
				result = strtoull(word, NULL, 10);
				break;
			}
	free(data);
	return result;
}

char *group(pid_t pid)
{
	char *data = proc_read(pid, "cgroup", 65536), *p, *s = NULL;

	p = data ? strstr(data, "0::/") : NULL;
	if (p) {
		p += 3;
		p[strcspn(p, "\r\n")] = 0;
		s = strdup(p);
	}
	free(data);
	return s;
}

/* Absolute symlinks must resolve inside the inspected root. Never concatenate
 * /proc/PID/root with an attacker-controlled absolute symlink.
 */
int rooted_open(int root, const char *p, int flags)
{
	struct open_how how = {.flags = flags | O_CLOEXEC,
			       .resolve = RESOLVE_IN_ROOT | RESOLVE_NO_MAGICLINKS};
	return syscall(SYS_openat2, root, p, &how, sizeof(how));
}

bool same_file(const struct stat *a, const struct stat *b)
{
	return a->st_dev == b->st_dev && a->st_ino == b->st_ino && a->st_size == b->st_size &&
	       a->st_mtim.tv_sec == b->st_mtim.tv_sec && a->st_mtim.tv_nsec == b->st_mtim.tv_nsec;
}
