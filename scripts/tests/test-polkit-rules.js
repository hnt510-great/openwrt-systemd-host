// Evaluate the installed rule order without starting polkit or changing the host.
'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const admins = [], rules = [];
const polkit = {
	addAdminRule: fn => admins.push(fn),
	addRule: fn => rules.push(fn),
	Result: { AUTH_ADMIN: 'auth_admin' }
};

for (const path of ['flatpak/files/05-openwrt-flatpak-admin.rules', 'polkit/files/10-openwrt-admin.rules'])
	vm.runInNewContext(fs.readFileSync('package/custom/' + path, 'utf8'), { polkit }, { filename: path });

function decide(callbacks, id, user = 'alice') {
	for (const rule of callbacks) {
		const result = rule({ id }, { user, local: true, active: true });
		if (result !== undefined)
			return result;
	}
}

assert.deepEqual(Array.from(decide(admins, 'org.freedesktop.Flatpak.app-install')), ['unix-group:sudo']);
for (const action of ['org.freedesktop.FlatpakOther', 'org.freedesktop.login1.reboot'])
	assert.deepEqual(Array.from(decide(admins, action)), ['unix-user:root']);

for (const op of ['power-off', 'reboot-multiple-sessions', 'halt', 'suspend', 'hibernate', 'set-user-linger']) {
	const action = 'org.freedesktop.login1.' + op;
	assert.equal(decide(rules, action), polkit.Result.AUTH_ADMIN);
	assert.equal(decide(rules, action, 'root'), undefined);
}
assert.equal(decide(rules, 'org.freedesktop.login1.lock-sessions'), undefined);
