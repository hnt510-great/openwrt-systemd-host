// SPDX-License-Identifier: GPL-2.0-only
#include "needrestart.h"
#include <sys/utsname.h>

/* Kernel inventories include per-file hashes for retained generations. */
#define MAX_KERNEL_BYTES (16 * 1024 * 1024)

void kernel_status(struct scan *ctx)
{
	json_object *o = json_object_new_object(),
		    *state = read_json_limit(path("/etc/openwrt-kernel/state.json"),
					     MAX_KERNEL_BYTES);
	struct utsname uts;
	const char *running;
	char *test = NULL;

	uname(&uts);
	running = uts.release;
#ifdef NEEDRESTART_TEST
	if (*test_root) {
		test = read_file(path("/release"), 512);
		if (test) {
			test[strcspn(test, "\n")] = 0;
			running = test;
		}
	}
#endif
	string(o, "running_release", running);
	string(o, "status", "unknown");
	json_object_object_add(ctx->report, "kernel", o);
	json_object *schema_id = get(state, "schema");
	int schema =
		json_object_is_type(schema_id, json_type_int) ? json_object_get_int(schema_id) : 0;

	if (schema != 1 && schema != 2) {
		string(o, "detail", "Kernel manager metadata unavailable or unsupported");
		problem(ctx, KERNEL, "unavailable", "Kernel activation status is unassessed");
		goto out;
	}
	if (*str(state, "phase") && strcmp(str(state, "phase"), "ready")) {
		string(o, "status", "activation-incomplete");
		problem(ctx, KERNEL, "adoption",
			"Kernel manager adoption is not complete; review kernelctl status/check");
		goto out;
	}
	if (schema == 2) {
		/* The configured boot default can also be a deliberate rollback. */
		const char *def = str(state, "default"), *counting = str(state, "counting");
		json_object *kernels = get(state, "kernels"), *entry = NULL;

		if (kernels && json_object_is_type(kernels, json_type_object) && *def)
			entry = get(kernels, def);
		string(o, "default_release", def);
		if (!json_object_is_type(entry, json_type_object) || !*str(entry, "release") ||
		    json_object_get_boolean(get(entry, "bad"))) {
			string(o, "status", "activation-incomplete");
			problem(ctx, KERNEL, "default-unregistered",
				"Default kernel is unavailable or rejected. Review kernelctl list/check.");
		} else if (strcmp(def, running) && strcmp(str(entry, "release"), running)) {
			string(o, "status", "reboot-pending");
			string(o, "pending_release", def);
			string(o, "recommended_action",
			       "The boot default differs from the running kernel. Schedule a reboot to run it.");
		} else if (*counting && !strcmp(counting, running)) {
			string(o, "status", "trial-running");
		} else {
			string(o, "status", "current");
		}
		goto out;
	}
	json_object *generations = get(state, "generations"), *current = NULL;

	if (generations && json_object_is_type(generations, json_type_object)) {
		json_object_object_foreach(generations, name, entry) {
			(void)name;
			if (!strcmp(str(entry, "release"), running))
				current = entry;
		}
	}
	if (!current || !*str(current, "abi")) {
		problem(ctx, KERNEL, "abi", "Running kernel has no verified ABI metadata");
		goto out;
	}
	string(o, "running_abi", str(current, "abi"));
	const char *pending = str(state, "pending");

	if (!*pending) {
		json_object *selected = read_json(path("/usr/share/openwrt-kernel/selected.json"));

		if (selected && *str(selected, "generation") &&
		    strcmp(str(selected, "generation"), running)) {
			string(o, "status", "activation-incomplete");
			problem(ctx, KERNEL, "unarmed",
				"Selected kernel is not running or armed; review kernelctl status/check before considering a reboot");
		} else {
			string(o, "status", "current");
		}
		if (selected)
			json_object_put(selected);
		goto out;
	}
	json_object *candidate = get(generations, pending);

	if (!candidate || !json_object_get_boolean(get(candidate, "ready")) ||
	    json_object_get_boolean(get(candidate, "failed")) || !*str(candidate, "abi")) {
		string(o, "status", "activation-incomplete");
		problem(ctx, KERNEL, "pending",
			"Pending kernel metadata is incomplete or rejected; review kernelctl status/check");
		goto out;
	}
	string(o, "pending_release", str(candidate, "release"));
	string(o, "pending_abi", str(candidate, "abi"));
	if (!strcmp(str(candidate, "release"), running)) {
		string(o, "status", "trial-running");
		goto out;
	}
	static char *const argv[] = {"/usr/sbin/grub-editenv", "/boot/grub/grubenv", "list", NULL};
	char *env;
#ifdef NEEDRESTART_TEST
	if (*test_root)
		env = read_file(path("/grubenv"), 65536);
	else
#endif
		env = command(ctx->deadline, 0, argv, 1500);
	char expected[512];

	snprintf(expected, sizeof(expected), "next_entry=owrt-%s", pending);
	bool armed = false;

	if (env) {
		char *save;

		for (char *p = strtok_r(env, "\n", &save); p; p = strtok_r(NULL, "\n", &save))
			if (!strcmp(p, expected))
				armed = true;
	}
	free(env);
	if (!armed) {
		string(o, "status", "activation-incomplete");
		problem(ctx, KERNEL, "trial",
			"Pending kernel is not verified as the GRUB trial selection");
	} else if (!strcmp(str(current, "abi"), str(candidate, "abi"))) {
		string(o, "status", "optional-same-abi-trial");
		string(o, "recommended_action",
		       "Same exact ABI: no required kernel reboot; an explicitly staged trial is optional");
	} else {
		string(o, "status", "reboot-pending");
		string(o, "recommended_action",
		       "A verified different-ABI kernel trial is ready; reboot deliberately during maintenance");
	}
out:
	free(test);
	if (state)
		json_object_put(state);
}
