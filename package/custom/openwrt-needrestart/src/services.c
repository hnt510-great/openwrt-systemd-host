// SPDX-License-Identifier: GPL-2.0-only
#include "needrestart.h"
#include <libubus.h>
#include <libubox/blobmsg_json.h>
#include <systemd/sd-login.h>

static void ubus_reply(struct ubus_request *req, int type, struct blob_attr *msg)
{
	char *s;
	json_object **result = req->priv;
	(void)type;
	s = blobmsg_format_json(msg, true);
	if (s) {
		if (*result)
			json_object_put(*result);
		*result = json_tokener_parse(s);
		free(s);
	}
}

static json_object *procd_snapshot(void)
{
	struct ubus_context *ctx;
	struct blob_buf b = {};
	uint32_t id;
	json_object *o = NULL;
	int ret;
#ifdef NEEDRESTART_TEST
	if (*test_root)
		return read_json(path("/ubus.json"));
#endif
	ctx = ubus_connect(NULL);
	if (!ctx)
		return NULL;
	ret = ubus_lookup_id(ctx, "service", &id);
	if (!ret) {
		blob_buf_init(&b, 0);
		blobmsg_add_u8(&b, "verbose", true);
		ret = ubus_invoke(ctx, id, "list", b.head, ubus_reply, &o, 1500);
		blob_buf_free(&b);
	}
	ubus_free(ctx);
	if (ret && o) {
		json_object_put(o);
		o = NULL;
	}
	return o;
}

/* Parse installed file ownership without recursively invoking APK under its lock. */
static void package_index(struct scan *ctx)
{
	FILE *f = fopen(path("/lib/apk/db/installed"), "r");
	char *line = NULL, name[256] = "", version[256] = "", dir[PATH_MAX] = "";
	json_object *current_owner = NULL;
	size_t cap = 0;
	ssize_t n;

	ctx->packages = json_object_new_object();
	if (!f) {
		problem(ctx, HOST, "apk-unavailable", "Host APK file ownership unavailable");
		return;
	}
	while ((n = getline(&line, &cap, f)) > 0) {
		if (millis() > ctx->deadline || n > PATH_MAX) {
			problem(ctx, HOST, "apk-limit", "APK ownership parsing limit reached");
			break;
		}
		line[strcspn(line, "\r\n")] = 0;
		if (!*line) {
			if (current_owner) {
				json_object_put(current_owner);
				current_owner = NULL;
			}
			name[0] = version[0] = dir[0] = 0;
			continue;
		}
		if (line[1] != ':')
			continue;
		switch (line[0]) {
		case 'P':
			if (current_owner) {
				json_object_put(current_owner);
				current_owner = NULL;
			}
			snprintf(name, sizeof(name), "%s", line + 2);
			break;
		case 'V':
			if (current_owner) {
				json_object_put(current_owner);
				current_owner = NULL;
			}
			snprintf(version, sizeof(version), "%s", line + 2);
			break;
		case 'F':
			snprintf(dir, sizeof(dir), "%s", line + 2);
			break;
		case 'R': {
			char file[PATH_MAX];

			if (!*name || snprintf(file, sizeof(file), "/%s%s%s", dir, *dir ? "/" : "",
					       line + 2) >= (int)sizeof(file))
				break;
			if (!current_owner) {
				current_owner = json_object_new_object();
				string(current_owner, "name", name);
				string(current_owner, "installed_version", version);
			}
			json_object_object_add(ctx->packages, file, json_object_get(current_owner));
			break;
		}
		}
	}
	if (current_owner)
		json_object_put(current_owner);
	if (ferror(f))
		problem(ctx, HOST, "apk-unavailable", "Host APK file ownership unavailable");
	free(line);
	fclose(f);
}

static void unit_name(struct scan *ctx, pid_t pid, char **unit, bool *user)
{
	*unit = NULL;
	*user = false;
	(void)ctx;
#ifdef NEEDRESTART_TEST
	if (*test_root) {
		char key[32];

		snprintf(key, sizeof(key), "%d", pid);
		json_object *o = get(ctx->owners, key);
		*unit = strdup(str(o, "unit"));
		*user = json_object_get_boolean(get(o, "user"));
		return;
	}
#endif
	if (sd_pid_get_user_unit(pid, unit) >= 0) {
		*user = true;
		return;
	}
	sd_pid_get_unit(pid, unit);
}

static bool valid_name(const char *s)
{
	if (!*s || strlen(s) > 200 || !isalnum((unsigned char)*s))
		return false;
	for (; *s; s++)
		if (!isalnum((unsigned char)*s) && !strchr("_.@:+-\\", *s))
			return false;
	return true;
}

static void unescape(char *s)
{
	char *out = s;

	for (char *p = s; *p; p++) {
		unsigned int v;

		if (p[0] == '\\' && p[1] == 'x' && isxdigit((unsigned char)p[2]) &&
		    isxdigit((unsigned char)p[3]) && sscanf(p + 2, "%2x", &v) == 1 && v &&
		    v < 128) {
			*out++ = v;
			p += 3;
		} else if (p[0] == '\\' && p[1] >= '0' && p[1] <= '7' && p[2] >= '0' &&
			   p[2] <= '7' && p[3] >= '0' && p[3] <= '7') {
			v = (p[1] - '0') * 64 + (p[2] - '0') * 8 + p[3] - '0';
			*out++ = v ? (char)v : '?';
			p += 3;
		} else {
			*out++ = *p;
		}
	}
	*out = 0;
}

static const char *procd_name(pid_t pid, const char *cg, json_object *snap, char name[256])
{
	/* The service slice also accounts for double forks and legacy scripts. */
	static const char prefix[] = "/openwrt.slice/openwrt-";

	if (cg && !strncmp(cg, prefix, sizeof(prefix) - 1)) {
		const char *p = cg + sizeof(prefix) - 1;
		const char *end = strstr(p, ".slice/");

		if (end && end - p < 256) {
			memcpy(name, p, end - p);
			name[end - p] = 0;
			unescape(name);
			if (valid_name(name))
				return name;
		}
	}
	if (snap) {
		json_object_object_foreach(snap, service, data) {
			json_object *instances = get(data, "instances");

			if (!json_object_is_type(instances, json_type_object) ||
			    !valid_name(service))
				continue;
			json_object_object_foreach(instances, instance, detail) {
				(void)instance;
				if (json_object_get_int64(get(detail, "pid")) == pid &&
				    json_object_get_boolean(get(detail, "running")))
					return service;
			}
		}
	}
	return NULL;
}

void ownership_init(struct scan *ctx)
{
	ctx->subjects = json_object_new_object();
	package_index(ctx);
	ctx->procd = procd_snapshot();
	if (!json_object_is_type(ctx->procd, json_type_object)) {
		json_object_put(ctx->procd);
		ctx->procd = NULL;
		problem(ctx, HOST, "procd",
			"Procd service ownership unavailable; some processes may be unassigned");
	}
#ifdef NEEDRESTART_TEST
	if (*test_root)
		ctx->owners = read_json(path("/ownership.json"));
#endif
}

void ownership_free(struct scan *ctx)
{
	json_object_put(ctx->subjects);
	json_object_put(ctx->packages);
	json_object_put(ctx->procd);
#ifdef NEEDRESTART_TEST
	json_object_put(ctx->owners);
#endif
}

static bool service_unit(const char *unit, bool user)
{
	return unit && valid_name(unit) && strlen(unit) > 8 &&
	       !strcmp(unit + strlen(unit) - 8, ".service") && (user || strncmp(unit, "user@", 5));
}

/* A procd jail or systemd service can have its own PID namespace. For
 * systemd use direct unit membership, not an arbitrary delegated descendant.
 * The caller must also verify the filesystem or executable identity.
 */
bool managed_process(struct scan *ctx, pid_t pid)
{
	char service[256], *cg = group(pid), *unit = NULL;
	bool managed = procd_name(pid, cg, ctx->procd, service) != NULL;
	const char *leaf = cg ? strrchr(cg, '/') : NULL;

	if (!managed && leaf) {
		bool user;

		unit_name(ctx, pid, &unit, &user);
		managed = service_unit(unit, user) && !strcmp(leaf + 1, unit);
	}
	free(unit);
	free(cg);
	return managed;
}

bool add_process(struct scan *ctx, pid_t pid, uint64_t start, json_object *files)
{
	char name[256], key[512], proc[64];
	char *unit = NULL, *cg = group(pid);
	const char *kind, *display = procd_name(pid, cg, ctx->procd, name);
	struct stat st;
	bool user = false;
	uid_t uid = 0;

	snprintf(proc, sizeof(proc), "/proc/%d", pid);
	if (!stat(path(proc), &st))
		uid = st.st_uid;

	if (display) {
		kind = "procd";
		uid = 0;
	} else {
		unit_name(ctx, pid, &unit, &user);
		if (service_unit(unit, user)) {
			kind = user ? "user-service" : "systemd";
			display = unit;
			if (!user)
				uid = 0;
			else if (!*test_root)
				sd_pid_get_owner_uid(pid, &uid);
		} else if (cg && strstr(cg, "/user.slice/")) {
			kind = "session";
			display = unit && valid_name(unit) ? unit : "user-session";
		} else {
			kind = "unmanaged";
			snprintf(name, sizeof(name), "PID %d", pid);
			display = name;
		}
	}

	/* Ownership lookup can race exit/reuse just like reading the mappings. */
	if (start_time(pid) != start) {
		free(unit);
		free(cg);
		return false;
	}
	snprintf(key, sizeof(key), "%s:%u:%s", kind, uid, display);
	json_object *o = get(ctx->subjects, key);

	if (!o) {
		o = json_object_new_object();
		string(o, "kind", kind);
		string(o, "name", display);
		number(o, "uid", uid);
		json_object_object_add(o, "processes", json_object_new_array());
		json_object_object_add(ctx->subjects, key, o);
	}
	json_object *p = json_object_new_object();

	number(p, "pid", pid);
	number(p, "start_time", start);
	json_object_object_add(p, "files", json_object_get(files));
	json_object_array_add(get(o, "processes"), p);
	free(unit);
	free(cg);
	return true;
}

/* Query the manager once per affected unit, after collecting all evidence.
 * A refusal, a stop that propagates, or missing information calls for review.
 * No unit names or command paths are supplied by configuration.
 */
static bool manual_restart(struct scan *ctx, json_object *service, bool user)
{
	char *const args[] = {"/usr/bin/systemctl",
			      user ? "--user" : "--system",
			      "show",
			      "--no-pager",
			      "--property=CanStart,CanStop,RefuseManualStart,RefuseManualStop",
			      "--property=RequiredBy,BoundBy,ConsistsOf,RemainAfterExit,Delegate",
			      "--property=ActiveState,MainPID,KillMode",
			      "--",
			      (char *)str(service, "name"),
			      NULL};
	char *data, *save, *line;
	bool start = false, stop = false, manual_start = false, manual_stop = false;
	bool active = false, group_kill = false, main_only = false;
	json_object *processes = get(service, "processes");
	json_object *first = json_object_array_get_idx(processes, 0);
	long main_pid = 0;

#ifdef NEEDRESTART_TEST
	if (*test_root) {
		char key[32];

		snprintf(key, sizeof(key), "%d", json_object_get_int(get(first, "pid")));
		json_object *fixture = get(ctx->owners, key);

		data = strdup(str(fixture, "properties"));
	} else
#endif
		data = command(ctx->deadline, json_object_get_int64(get(service, "uid")), args,
			       1000);

	if (!data)
		return false;
	for (line = strtok_r(data, "\n", &save); line; line = strtok_r(NULL, "\n", &save)) {
		if (!strcmp(line, "CanStart=yes"))
			start = true;
		else if (!strcmp(line, "CanStop=yes"))
			stop = true;
		else if (!strcmp(line, "RefuseManualStart=no"))
			manual_start = true;
		else if (!strcmp(line, "RefuseManualStop=no"))
			manual_stop = true;
		else if (!strcmp(line, "ActiveState=active"))
			active = true;
		else if (!strcmp(line, "KillMode=control-group"))
			group_kill = true;
		else if (!strcmp(line, "KillMode=process") || !strcmp(line, "KillMode=mixed"))
			main_only = true;
		else if (!strncmp(line, "MainPID=", 8)) {
			char *end;

			main_pid = strtol(line + 8, &end, 10);
			if (*end || main_pid <= 0 || main_pid > INT_MAX) {
				free(data);
				return false;
			}
		} else if (strcmp(line, "RequiredBy=") && strcmp(line, "BoundBy=") &&
			   strcmp(line, "ConsistsOf=") && strcmp(line, "RemainAfterExit=no") &&
			   strcmp(line, "Delegate=no")) {
			free(data);
			return false;
		}
	}
	free(data);
	if (!start || !stop || !manual_start || !manual_stop || !active || !main_pid)
		return false;
	/* A cgroup can outlive its unit. Only assume a graceful stop of
	 * non-main processes when the manager signals the entire group.
	 */
	return group_kill || (main_only && length(processes) == 1 &&
			      json_object_get_int64(get(first, "pid")) == main_pid);
}

void service_advice(struct scan *ctx)
{
	json_object_object_foreach(ctx->subjects, key, o) {
		(void)key;
		const char *kind = str(o, "kind"), *name = str(o, "name");
		bool user = !strcmp(kind, "user-service");
		bool disruptive = !strcmp(kind, "systemd") || !strcmp(kind, "procd");
		char action[512];
		json_object *first = json_object_array_get_idx(get(o, "processes"), 0);

		if (json_object_get_int(get(first, "pid")) == 1 ||
		    ((user || !strcmp(kind, "systemd")) && !manual_restart(ctx, o, user))) {
			disruptive = true;
			snprintf(action, sizeof(action),
				 "Maintenance review required before restarting this service");
		} else if (!strcmp(kind, "procd")) {
			snprintf(action, sizeof(action), "/etc/init.d/%s restart", name);
		} else if (user || !strcmp(kind, "systemd")) {
			snprintf(action, sizeof(action),
				 user ? "As owning user: systemctl --user restart '%s'"
				      : "systemctl restart '%s'",
				 name);
		} else if (!strcmp(kind, "session")) {
			snprintf(action, sizeof(action),
				 "Restart the affected application or log out and log back in");
		} else {
			snprintf(
				action, sizeof(action),
				"Identify the process owner and restart through its lifecycle controller");
		}
		string(o, "recommended_action", action);
		json_object_object_add(o, "disruptive", json_object_new_boolean(disruptive));
		json_object_array_add(get(ctx->report, "services"), json_object_get(o));
	}
}
