#!/usr/bin/env perl
use FindBin;
use lib "$FindBin::Bin";
use strict;
use metadata;
use Getopt::Long;
use Time::Piece;
use JSON::PP;
use Digest::MD5 qw(md5_hex);

my $selective = 0;
my $kernel_track = 0;
my $config_file;
my $kernel_manifest_file;
my $m2_manifest_file;
my $root_manifest_file;
my $repo_metadata_file;
my $extra_packages = '';

sub load_dotconfig($) {
	my $path = shift;
	my %cfg;
	open my $fh, '<', $path or die "Cannot open config '$path': $!\n";
	while (<$fh>) {
		chomp;
		if (/^CONFIG_([A-Za-z0-9_.\-]+)=(.+)$/) {
			$cfg{$1} = $2;
		}
	}
	close $fh;
	return %cfg;
}

sub load_kernel_manifest_pkgs($) {
	my $path = shift;
	my %pkgs;
	return %pkgs unless defined $path && $path ne '' && -f $path;
	open my $fh, '<', $path or die "Cannot open kernel manifest '$path': $!\n";
	local $/;
	my $raw = <$fh>;
	close $fh;
	my $data = JSON::PP->new->utf8->decode($raw);
	if (ref($data) eq 'HASH' && ref($data->{packages}) eq 'HASH') {
		for my $entries ($data->{packages}, $data->{support_packages} // {}) {
			@pkgs{keys %$entries} = values %$entries;
		}
	}
	return %pkgs;
}

sub load_m2_selection($) {
	my $path = shift;
	return ({}, {}, 0) unless defined $path;
	open my $fh, '<', $path or die "Cannot open M2 manifest '$path': $!\n";
	local $/;
	my $data = JSON::PP->new->utf8->decode(<$fh>);
	close $fh;
	die "Missing M2 package selection in '$path'\n" unless ref($data->{build_inputs}{packages}) eq 'HASH';
	my @selections;
	for my $section (qw(build_inputs bootstrap_uapi_inputs)) {
		my %selection;
		my $packages = $data->{$section}{packages} // {};
		for my $source (keys %$packages) {
			my $names = $packages->{$source}{selection};
			die "Invalid M2 selection for '$source' in '$path'\n" unless ref($names) eq 'ARRAY' && @$names;
			# Tools used to build GCC affect its fingerprint but their M1
			# binaries are never shipped in the signed M2 root.
			next if ($packages->{$source}{stage} // '') eq 'm1-host-tools';
			$selection{$source} = { map { $_ => 1 } @$names };
		}
		push @selections, \%selection;
	}
	my $root_only = ($data->{schema_version} // 0) == 2
		&& ($data->{build_inputs}{bootstrap}{frozen_packages} // '') eq 'root';
	return (@selections, $root_only);
}

sub load_root_manifest_pkgs($) {
	my $path = shift;
	my %pkgs;
	return %pkgs unless defined $path && $path ne '' && -f $path;
	open my $fh, '<', $path or die "Cannot open root manifest '$path': $!\n";
	local $/;
	my $raw = <$fh>;
	close $fh;
	my $data = JSON::PP->new->utf8->decode($raw);
	if (ref($data) eq 'HASH' && ref($data->{installed_packages}) eq 'HASH') {
		for my $name (keys %{$data->{installed_packages}}) {
			$pkgs{$name} = $data->{installed_packages}{$name};
		}
	}
	for my $name (keys %{$data->{overlay_tools} // {}}) {
		my $tool = $data->{overlay_tools}{$name};
		die "Invalid overlay tool $name in $path\n" unless $tool->{version} && $tool->{sha256} =~ /^[0-9a-f]{64}$/;
		$pkgs{$name} = $tool->{version};
	}
	return %pkgs;
}

sub load_repo_apk_depends($) {
	my $path = shift;
	return () unless defined $path;
	open my $fh, '<', $path or die "Cannot open signed repository metadata '$path': $!\n";
	local $/;
	my $data = JSON::PP->new->utf8->decode(<$fh>);
	close $fh;
	return map { $_->{pkg_full} => $_->{depends} } values %{$data->{apks}};
}

sub _eval_cfg_atom($$) {
	my ($tok, $cfg) = @_;
	if ($tok =~ /^([A-Za-z0-9_.\-]+)(==|!=|=)(.+)$/) {
		my ($sym, $op, $val) = ($1, $2, $3);
		my $cur = defined $cfg->{$sym} ? $cfg->{$sym} : 'n';
		return ($op eq '!=') ? ($cur ne $val ? 1 : 0) : ($cur eq $val ? 1 : 0);
	}
	my $cur = $cfg->{$tok};
	return (defined $cur && $cur ne '' && $cur ne 'n') ? 1 : 0;
}

sub eval_config_expr($$) {
	my ($expr, $cfg) = @_;
	return 1 if !defined $expr || $expr eq '';
	my @tokens;
	my $s = $expr;
	while ($s =~ /\G\s*(?:(&&|\|\||!=|==|[()!])|([A-Za-z0-9_.\-]+(?:(?:==|!=|=)[A-Za-z0-9_.\-\"]+)*))/gc) {
		push @tokens, defined $1 ? $1 : $2;
	}
	my $pos = 0;
	my ($parse_or, $parse_and, $parse_unary);
	$parse_unary = sub {
		return 0 if $pos >= @tokens;
		my $t = $tokens[$pos];
		if ($t eq '!') {
			$pos++;
			return $parse_unary->() ? 0 : 1;
		}
		if ($t eq '(') {
			$pos++;
			my $v = $parse_or->();
			$pos++ if $pos < @tokens && $tokens[$pos] eq ')';
			return $v;
		}
		$pos++;
		return _eval_cfg_atom($t, $cfg);
	};
	$parse_and = sub {
		my $v = $parse_unary->();
		while ($pos < @tokens && $tokens[$pos] eq '&&') {
			$pos++;
			my $r = $parse_unary->();
			$v = ($v && $r) ? 1 : 0;
		}
		return $v;
	};
	$parse_or = sub {
		my $v = $parse_and->();
		while ($pos < @tokens && $tokens[$pos] eq '||') {
			$pos++;
			my $r = $parse_and->();
			$v = ($v || $r) ? 1 : 0;
		}
		return $v;
	};
	my $result = $parse_or->();
	# Release the recursive parser closures between fixed-point passes.
	($parse_unary, $parse_and, $parse_or) = ();
	return $result;
}

sub package_apk_name {
	my ($pkg) = @_;
	my $name = $pkg->{name};
	return $name if $name =~ /^kmod-/ || !defined $pkg->{abi_version};
	return $name . ($name =~ /\d$/ ? "-" : "") . $pkg->{abi_version};
}

sub package_abi_names() {
	my %abimap;
	my @abipkgs = grep { !/^kmod-/ and defined $package{$_}->{abi_version} } keys %package;
	foreach my $name (@abipkgs) {
		$abimap{package_apk_name($package{$name})} = $name;
	}
	return %abimap;
}

sub parse_make_metadata() {
	parse_package_metadata($ARGV[0]) or exit 1;

	# Runtime dependencies may use the APK name with its ABI suffix.
	# Keep explicit package names and virtual providers authoritative.
	my %abi_names = package_abi_names();
	for my $alias (keys %abi_names) {
		$vpackage{$alias} //= [ $package{$abi_names{$alias}} ];
	}
}

sub resolve_native_dep_pkg($$) {
	my ($name, $active) = @_;
	return $package{$name} if $active->{$name} && defined $package{$name};
	my $vlist = $vpackage{$name};
	return $package{$name} unless defined $vlist && @$vlist;
	my @cands = grep { !$_->{buildonly} } @$vlist;
	@cands = @$vlist unless @cands;
	for my $p (@cands) {
		return $p if $active->{$p->{name}};
	}
	return $package{$name} if defined $package{$name};
	for my $p (@cands) {
		return $p if $p->{variant_default};
	}
	return $cands[0];
}

sub version_to_num($) {
	my $str = shift;
	my $num = 0;

	if (defined($str) && $str =~ /^\d+(?:\.\d+)+$/)
	{
		my @n = (split(/\./, $str), 0, 0, 0, 0);
		$num = ($n[0] << 24) | ($n[1] << 16) | ($n[2] << 8) | $n[3];
	}

	return $num;
}

sub version_filter_list(@) {
	my $cmpver = version_to_num(shift @_);
	my @items;

	foreach my $item (@_)
	{
		if ($item =~ s/@(lt|le|gt|ge|eq|ne)(\d+(?:\.\d+)+)\b//)
		{
			my $op = $1;
			my $symver = version_to_num($2);

			if ($symver > 0 && $cmpver > 0)
			{
				next unless (($op eq 'lt' && $cmpver <  $symver) ||
				             ($op eq 'le' && $cmpver <= $symver) ||
				             ($op eq 'gt' && $cmpver >  $symver) ||
				             ($op eq 'ge' && $cmpver >= $symver) ||
				             ($op eq 'eq' && $cmpver == $symver) ||
				             ($op eq 'ne' && $cmpver != $symver));
			}
		}

		push @items, $item;
	}

	return @items;
}

sub gen_kconfig_overrides() {
	my %config;
	my %kconfig;
	my $package;
	my $pkginfo = shift @ARGV;
	my $cfgfile = shift @ARGV;
	my $patchver = shift @ARGV;

	# parameter 2: build system config
	open FILE, "<$cfgfile" or return;
	while (<FILE>) {
		/^(CONFIG_.+?)=(.+)$/ and $config{$1} = 1;
	}
	close FILE;

	# parameter 1: package metadata
	open FILE, "<$pkginfo" or return;
	while (<FILE>) {
		/^Package:\s*(.+?)\s*$/ and $package = $1;
		/^Kernel-Config:\s*(.+?)\s*$/ and do {
			my @config = split /\s+/, $1;
			foreach my $config (version_filter_list($patchver, @config)) {
				my $val = 'm';
				my $override;
				if ($config =~ /^(.+?)=(.+)$/) {
					$config = $1;
					$override = 1;
					$val = $2;
				}
				if ($config{"CONFIG_PACKAGE_$package"} and ($config ne 'n')) {
					next if $kconfig{$config} eq 'y';
					$kconfig{$config} = $val;
				} elsif (!$override) {
					$kconfig{$config} or $kconfig{$config} = 'n';
				}
			}
		};
	};
	close FILE;

	foreach my $kconfig (sort keys %kconfig) {
		if ($kconfig{$kconfig} eq 'n') {
			print "# $kconfig is not set\n";
		} else {
			print "$kconfig=$kconfig{$kconfig}\n";
		}
	}
}

my %dep_check;
sub __find_package_dep($$) {
	my $pkg = shift;
	my $name = shift;
	my $deps = $pkg->{depends};

	return 0 unless defined $deps;
	foreach my $vpkg (@{$deps}) {
		foreach my $dep (@{$vpackage{$vpkg}}) {
			next if $dep_check{$dep->{name}};
			$dep_check{$dep->{name}} = 1;
			return 1 if $dep->{name} eq $name;
			return 1 if (__find_package_dep($dep, $name) == 1);
		}
	}
	return 0;
}

# wrapper to avoid infinite recursion
sub find_package_dep($$) {
	my $pkg = shift;
	my $name = shift;

	%dep_check = ();
	return __find_package_dep($pkg, $name);
}

sub package_depends($$) {
	my $a = shift;
	my $b = shift;
	my $ret;

	return 0 if ($a->{submenu} ne $b->{submenu});
	if (find_package_dep($a, $b->{name}) == 1) {
		$ret = 1;
	} elsif (find_package_dep($b, $a->{name}) == 1) {
		$ret = -1;
	} else {
		return 0;
	}
	return $ret;
}

# A selected dependency can repeat a condition inherited from its caller.
# Recognize complete conjunction terms, including parenthesized conditions,
# without treating terms inside a disjunction or negation as mandatory.
sub condition_has_term {
	my ($condition, $term) = @_;
	$condition =~ s/^\s+|\s+$//g;
	return 1 if $condition eq $term;

	my $depth = 0;
	my $start = 0;
	my @parts;
	my $enclosed = substr($condition, 0, 1) eq '(';
	for (my $i = 0; $i < length($condition); $i++) {
		my $char = substr($condition, $i, 1);
		$depth++ if $char eq '(';
		$depth-- if $char eq ')';
		return 0 if !$depth && substr($condition, $i, 2) eq '||';
		if (!$depth && substr($condition, $i, 2) eq '&&') {
			push @parts, substr($condition, $start, $i - $start);
			$start = $i + 2;
			$i++;
		}
		if (!$depth && $i < length($condition) - 1 && $char eq ')') {
			$enclosed = 0;
		}
	}
	if (@parts) {
		push @parts, substr($condition, $start);
		return scalar grep { condition_has_term($_, $term) } @parts;
	}
	return condition_has_term(substr($condition, 1, -1), $term)
		if $enclosed && substr($condition, -1) eq ')';
	return 0;
}

sub mconf_depends {
	my $pkgname = shift;
	my $depends = shift;
	my $only_dep = shift;
	my $res;
	my $dep = shift;
	my $seen = shift;
	my $parent_condition = shift;
	my $guarded = shift || {};
	$dep or $dep = {};
	$seen or $seen = {};
	my @t_depends;

	$depends or return;
	my @depends = @$depends;
	foreach my $depend (@depends) {
		my $m = "depends on";
		my $flags = "";
		$depend =~ s/^([@\+]+)// and $flags = $1;
		my $condition = $parent_condition;

		$depend = $2 if	$depend =~ /^(.+):(.+)$/ and $dep->{$1} eq 'select';

		next if $condition eq $depend;
		next if $seen->{"$parent_condition:$depend"};
		next if $seen->{":$depend"};
		$seen->{"$parent_condition:$depend"} = 1;
		if ($depend =~ /^(.+):(.+)$/) {
			if ($1 ne "PACKAGE_$pkgname") {
				if ($condition) {
					$condition = "$condition && $1";
				} else {
					$condition = $1;
				}
			}
			$depend = $2;
		}
		if ($flags =~ /\+/) {
			my $vdep = $vpackage{$depend};
			my $rank;
			my $negation;
			if ($vdep) {
				my @vdeps;

				foreach my $v (@$vdep) {
					next if $v->{buildonly};
					if ($v->{variant_default}) {
						unshift @vdeps, $v->{name};
					} else {
						push @vdeps, $v->{name};
					}
				}

				$depend = shift @vdeps;

				if (@vdeps > 1) {
					$rank = join("&&", map { "PACKAGE_$_<PACKAGE_$pkgname" } @vdeps);
					$negation = '!('.join("||", map { "PACKAGE_$_" } @vdeps).')';
				} elsif (@vdeps > 0) {
					$rank = "PACKAGE_${vdeps[0]}<PACKAGE_$pkgname";
					$negation = '!PACKAGE_'.$vdeps[0];
				}
			}

			# "select X if X" cannot raise X, even when X=m. Its own
			# constraints still apply at X. A ranked provider can select
			# another package and must retain its fallback constraints.
			next if !defined($rank) && $flags !~ /@/ && $condition eq "PACKAGE_$depend";

			# Menuconfig will not treat 'select FOO' as a real dependency
			# thus if FOO depends on other config options, these dependencies
			# will not be checked. To fix this, we simply emit all of FOO's
			# depends here as well. Re-emitted deps carry the pre-rank
			# negation instead of the rank, as before 1fd50531.
			my $reemit = $condition;
			$reemit = ($reemit ? "$reemit && " : '') . $negation if defined $negation;
			$package{$depend} and push @t_depends, [ $package{$depend}->{depends}, $reemit ];

			$m = "select";
			next if $only_dep;

			$flags =~ /@/ or $depend = "PACKAGE_$depend";

			# arbitration gate for select emission only (1fd50531's charter);
			# re-emission above carries the negation instead of the rank
			if (defined $rank) {
				$condition = ($condition ? "$condition && " : '') . $rank;
			}
		} else {
			my $vdep = $vpackage{$depend};
			if ($vdep && @$vdep > 0) {
				$depend = join("||", map { "PACKAGE_".$_->{name} } @$vdep);
			} else {
				$flags =~ /@/ or $depend = "PACKAGE_$depend";
			}
		}

		if ($condition) {
			if ($m =~ /select/) {
				next if $depend eq $condition;
				$depend = "$depend if $condition";
			} else {
				next if $dep->{"$depend if $condition"};
				# These target feature gates are bools, so !(feature && gate) ||
				# gate is always true. Keeping it creates spurious Kconfig
				# edges. Do not generalize to tristates: !m || m is m.
				next if $depend =~ /^!?(?:LINUX_\d+_\d+|IPV6|USE_GLIBC|NATIVE_AMD64_KERNEL|
					TARGET_x86_64|LIBGLVND_GLX|HAS_LUAJIT_ARCH|HAS_LUAJIT_CLASSIC_ARCH)$/x &&
					condition_has_term($condition, $depend);
				unless ($dep->{$condition} eq 'select') {
					my $gate = $depend;
					$depend = "!($condition) || $gate";
					$guarded->{$depend} = $gate;
				}
			}
		}
		$dep->{$depend} =~ /select/ or $dep->{$depend} = $m;
	}

	foreach my $tdep (@t_depends) {
		mconf_depends($pkgname, $tdep->[0], 1, $dep, $seen, $tdep->[1], $guarded);
	}
	return if $only_dep;

	foreach my $depend (sort keys %$dep) {
		my $m = $dep->{$depend};
		# Once all paths are known, G && (!C || G) reduces to G even
		# for tristates. A select is not an unconditional constraint.
		next if $m eq 'depends on' && exists $guarded->{$depend} &&
			($dep->{$guarded->{$depend}} // '') eq 'depends on';
		$res .= "\t\t$m $depend\n";
	}
	return $res;
}

sub mconf_conflicts {
	my $pkgname = shift;
	my $depends = shift;
	my $res = "";

	foreach my $depend (@$depends) {
		next unless $package{$depend};
		$res .= "\t\tdepends on m || (PACKAGE_$depend != y)\n";
	}
	return $res;
}

sub add_implicit_provides_conflicts {
	foreach my $provide (keys %vpackage) {
		next if $provide =~ /-any$/;

		my $providers = $vpackage{$provide};
		next unless $providers && @$providers > 1;

		my $default_pkg;
		my @non_defaults;

		foreach my $pkg (@$providers) {
			next if $pkg->{buildonly};
			if ($pkg->{variant_default}) {
				$default_pkg = $pkg;
			} else {
				push @non_defaults, $pkg;
			}
		}

		next unless $default_pkg && @non_defaults;

		my %existing_conflicts;
		if ($default_pkg->{conflicts}) {
			%existing_conflicts = map { $_ => 1 } @{$default_pkg->{conflicts}};
		}

		foreach my $non_default (@non_defaults) {
			next if $existing_conflicts{$non_default->{name}};

			my $already_conflicts = 0;
			if ($non_default->{conflicts}) {
				foreach my $c (@{$non_default->{conflicts}}) {
					if ($c eq $default_pkg->{name}) {
						$already_conflicts = 1;
						last;
					}
				}
			}
			next if $already_conflicts;

			$default_pkg->{conflicts} ||= [];
			push @{$default_pkg->{conflicts}}, $non_default->{name};
		}
	}
}

sub print_package_config_category($) {
	my $cat = shift;
	my %menus;
	my %menu_dep;

	return unless $category{$cat};

	print "menu \"$cat\"\n\n";
	my %spkg = %{$category{$cat}};

	foreach my $spkg (sort {uc($a) cmp uc($b)} keys %spkg) {
		foreach my $pkg (@{$spkg{$spkg}}) {
			next if $pkg->{buildonly};
			my $menu = $pkg->{submenu};
			if ($menu) {
				$menu_dep{$menu} or $menu_dep{$menu} = $pkg->{submenudep};
			} else {
				$menu = 'undef';
			}
			$menus{$menu} or $menus{$menu} = [];
			push @{$menus{$menu}}, $pkg;
		}
	}
	my @menus = sort {
		($a eq 'undef' ?  1 : 0) or
		($b eq 'undef' ? -1 : 0) or
		($a cmp $b)
	} keys %menus;

	foreach my $menu (@menus) {
		my @pkgs = sort {
			package_depends($a, $b) or
			($a->{name} cmp $b->{name})
		} @{$menus{$menu}};
		if ($menu ne 'undef') {
			$menu_dep{$menu} and print "if $menu_dep{$menu}\n";
			print "menu \"$menu\"\n";
		}
		foreach my $pkg (@pkgs) {
			next if $pkg->{src}{ignore};
			my $title = $pkg->{name};
			my $c = (72 - length($pkg->{name}) - length($pkg->{title}));
			if ($c > 0) {
				$title .= ("." x $c). " ". $pkg->{title};
			}
			$title = "\"$title\"";
			print "\t";
			$pkg->{menu} and print "menu";
			print "config PACKAGE_".$pkg->{name}."\n";
			$pkg->{hidden} and $title = "";
			print "\t\t".($pkg->{tristate} ? 'tristate' : 'bool')." $title\n";
			print "\t\tdefault y if DEFAULT_".$pkg->{name}."\n";
			unless ($pkg->{hidden}) {
				my @def = ("ALL");
				if (!exists($pkg->{repository})) {
					push @def, "ALL_NONSHARED";
				}
				if ($pkg->{name} =~ /^kmod-/) {
					push @def, "ALL_KMODS";
				}
				$pkg->{default} ||= "m if " . join("||", @def);
			}
			if ($pkg->{default}) {
				foreach my $default (split /\s*,\s*/, $pkg->{default}) {
					print "\t\tdefault $default\n";
				}
			}
			print mconf_depends($pkg->{name}, $pkg->{depends}, 0);
			print mconf_depends($pkg->{name}, $pkg->{mdepends}, 0);
			print mconf_conflicts($pkg->{name}, $pkg->{conflicts});
			print "\t\thelp\n";
			print $pkg->{description};
			print "\n";

			$pkg->{config} and print $pkg->{config}."\n";
		}
		if ($menu ne 'undef') {
			print "endmenu\n";
			$menu_dep{$menu} and print "endif\n";
		}
	}
	print "endmenu\n\n";

	undef $category{$cat};
}

sub print_package_overrides() {
	keys %overrides > 0 or return;
	print "\tconfig OVERRIDE_PKGS\n";
	print "\t\tstring\n";
	print "\t\tdefault \"".join(" ", sort keys %overrides)."\"\n\n";
}

sub gen_package_config() {
	parse_package_metadata($ARGV[0]) or exit 1;
	add_implicit_provides_conflicts();
	print "menuconfig IMAGEOPT\n\tbool \"Image configuration\"\n\tdefault n\n";
	print "source \"package/*/image-config.in\"\n";
	if (scalar glob "package/feeds/*/*/image-config.in") {
	    print "source \"package/feeds/*/*/image-config.in\"\n";
	}
	print_package_config_category 'Hardware support';
	print_package_config_category 'Base system';
	foreach my $cat (sort {uc($a) cmp uc($b)} keys %category) {
		print_package_config_category $cat;
	}
	print_package_overrides();
}

sub and_condition($) {
	my $condition = shift;
	my @spl_and = split('\&\&', $condition);
	if (@spl_and == 1) {
		return "\$(CONFIG_$spl_and[0])";
	}
	return "\$(and " . join (',', map("\$(CONFIG_$_)", @spl_and)) . ")";
}

sub gen_condition ($) {
	my $condition = shift;
	# remove '!()', just as include/package-pack.mk does
	$condition =~ s/[()!]//g;
	return join("", map(and_condition($_), split('\|\|', $condition)));
}

sub get_conditional_dep($$) {
	my $condition = shift;
	my $depstr = shift;
	if ($condition) {
		if ($condition =~ /^!(.+)/) {
			return "\$(if " . gen_condition($1) . ",,$depstr)";
		} else {
			return "\$(if " . gen_condition($condition) . ",$depstr)";
		}
	} else {
		return $depstr;
	}
}

sub is_kernel_track_package {
	my ($pkg) = @_;
	my ($name, $path) = ($pkg->{name}, $pkg->{src}{path});
	return $name =~ /^kmod-/
		|| $path =~ m{^firmware/}
		|| $path eq 'custom/kernel-dev-headers'
		|| ($path eq 'kernel/mac80211' && $name eq 'mac80211-uapi-headers')
		|| ($path eq 'boot/grub2' && $pkg->{variant} && $pkg->{variant} =~ /^(?:pc|efi)$/);
}

sub gen_kernel_selection {
	die "kernel-selection requires --config <path>\n" unless defined $config_file;
	parse_package_metadata($ARGV[0]) or exit 1;
	my %cfg = load_dotconfig($config_file);
	my %selected;
	my @missing;
	for my $key (sort keys %cfg) {
		next unless $key =~ /^PACKAGE_(.+)$/;
		my $name = $1;
		next unless $cfg{$key} =~ /^[ym]$/;
		my $pkg = $package{$name};
		if (!defined $pkg) {
			push @missing, $name if $name =~ /^(?:kmod-.+|grub2(?:-efi)?|kernel-dev-headers|mac80211-uapi-headers)$/;
			next;
		}
		next unless is_kernel_track_package($pkg);
		$selected{$name} = {
			source_path => $pkg->{src}{path},
			variant => $pkg->{variant} // '',
		};
	}
	die "Unresolved Track 1 packages: " . join(', ', @missing) . "\n" if @missing;
	# The kernel recipe builds its APK directly without a Kconfig package symbol.
	$selected{kernel} = {source_path => 'kernel/linux', variant => ''} unless $cfg{NATIVE_AMD64_KERNEL};
	print JSON::PP->new->canonical->encode(\%selected), "\n";
}

# DUMP runs without .config. Keep native conditions in metadata and expand
# explicit string lists only when the effective build configuration is known.
sub native_config_packages {
	my ($cfg, $key, $runtime) = @_;
	die "Invalid native package list symbol '$key'\n" unless $key =~ /^[A-Za-z0-9_.-]+$/;
	my $value = $cfg->{$key} // '';
	$value =~ s/^"(.*)"$/$1/;
	my @packages = split ' ', $value;
	for my $name (@packages) {
		$name =~ s/^\+// if $runtime;
		die "Invalid APK name '$name' in CONFIG_$key\n"
			unless $name =~ /^[A-Za-z0-9_][A-Za-z0-9_.+-]*$/;
	}
	return @packages;
}

sub prepare_native_dependencies {
	my ($cfg) = @_;
	my $atom = qr/!?[A-Za-z0-9_.-]+/;
	my $condition = qr/$atom(?:(?:&&|\|\|)$atom)*/;
	for my $owner (values %srcpackage, values %package) {
		if (my $key = $owner->{native_runtime_config}) {
			my @names = native_config_packages($cfg, $key, 1);
			$owner->{native_runtime_packages} = {map { $_ => 1 } @names};
			push @{$owner->{depends}}, @names;
		}
		for my $kind (qw(native_dev_depends native_tool_depends)) {
			next unless $owner->{$kind};
			my @requests;
			for my $token (@{$owner->{$kind}}) {
				if ($kind eq 'native_tool_depends' && $token =~ /^\@(.+)$/) {
					push @requests, native_config_packages($cfg, $1, 0);
					next;
				}
				die "Invalid $kind request '$token' in '$owner->{name}'\n"
					unless $token =~ /^(?:$condition:)?[A-Za-z0-9_][A-Za-z0-9_.+-]*$/;
				push @requests, $token;
			}
			$owner->{$kind} = \@requests;
		}
	}
}

sub gen_package_mk_selective() {
	die "--selective requires --config <path>\n" unless defined $config_file && $config_file ne '';
	parse_make_metadata();
	my %cfg = load_dotconfig($config_file);
	prepare_native_dependencies(\%cfg);
	my %kernel_pkgs = load_kernel_manifest_pkgs($kernel_manifest_file);
	my ($m2, $bootstrap, $root_only) = load_m2_selection($m2_manifest_file);
	if (($cfg{NATIVE_AMD64_KERNEL} // '') eq 'y') {
		die "Missing amd64 kernel group\n" unless $kernel_track || $kernel_pkgs{'linux-image-amd64'};
		# Runtime dependencies on drivers are satisfied by the common kernel.
		# Keep firmware, the kmod program and all non-driver dependencies.
		for my $pkg (values %package) {
			@{$pkg->{depends}} = grep { !/(?:^|:)[+]?(?:kmod-|kernel-dev-headers$)/ } @{$pkg->{depends} || []};
		}
	}
	my %root_pkgs = load_root_manifest_pkgs($root_manifest_file);
	my %repo_depends = load_repo_apk_depends($repo_metadata_file);
	my $have_kernel_manifest = (defined $kernel_manifest_file && $kernel_manifest_file ne '' && -f $kernel_manifest_file) ? 1 : 0;

	my %active_pkg;
	my %extra_pkg;
	# Track the actual compile graph as well as the package selection. A
	# selected target does not activate its same-source /host recipe.
	my (%compile_edges, %compile_roots, @diagnostics);
	# A prebuilt Track 1 APK can require packages produced by this Make graph.
	# Follow the actual signed APK relationships when the recipe graph enters Track 1.
	my $kernel_runtime_deps = sub {
		my ($start_name) = @_;
		return () unless %kernel_pkgs && %repo_depends;
		my %seen;
		my %runtime;
		my @stack = ($start_name);
		while (@stack) {
			my $cur = pop @stack;
			next if $seen{$cur}++;
			if ($kernel_pkgs{$cur}) {
				for my $dep (@{$repo_depends{$cur} || []}) {
					if ($kernel_pkgs{$dep}) {
						push @stack, $dep;
					} else {
						my $dp = resolve_native_dep_pkg($dep, \%active_pkg);
						die "Track 1 APK '$cur' requires '$dep' with no native recipe\n" unless defined $dp;
						$runtime{$dp->{name}} = $dp;
					}
				}
				next;
			}
			my $p = $package{$cur};
			next unless $p;
			for my $raw_dep (@{$p->{depends} || []}) {
				next if $raw_dep =~ /@/;
				my $d = $raw_dep;
				my $c = '';
				$d =~ s/\+//g;
				if ($d =~ /^(.+):(.+)$/) {
					($c, $d) = ($1, $2);
				}
				next if $c ne '' && !eval_config_expr($c, \%cfg);
				my $dp = resolve_native_dep_pkg($d, \%active_pkg);
				push @stack, $dp->{name} if defined $dp;
			}
		}
		return map { $runtime{$_} } sort keys %runtime;
	};
	# Resolve in activation order: an earlier dependency can select the
	# provider for a later one. Only report missing dependencies when emitting edges.
	my %providers;
	my $each_native_dep = sub {
		my ($visit, $source, @owners) = @_;
		for my $kind (qw(native_dev_depends native_tool_depends)) {
			my $tool = $kind eq 'native_tool_depends';
			for my $tok (map { @{$_->{$kind} || []} } @owners) {
				my ($cond, $dep) = $tok =~ /^(.+):(.+)$/ ? ($1, $2) : ('', $tok);
				next if $cond ne '' && !eval_config_expr($cond, \%cfg);
				next if $tool && $root_pkgs{$dep};
				# Kernel-generated packages (notably linux-headers-amd64)
				# have no BuildPackage stanza. Their signed dependencies still
				# go through kernel_runtime_deps in both passes.
				my $dp = $kernel_pkgs{$dep} ? {name => $dep} : resolve_native_dep_pkg($dep, \%active_pkg);
				unless (defined $dp) {
					next unless defined $source;
					push @diagnostics, [$source, '', $tool ? 'native tool' : 'native', $dep];
					next;
				}
				# Record only the final graph's choices. Development hashes
				# belong to the base package, tool identities to the full APK.
				my $provider = $tool ? package_apk_name($dp) : $dp->{name};
				if (defined $source && $provider ne $dep) {
					$providers{($tool ? 'tool:' : 'dev:') . $dep} = $provider;
				}
				next if $tool && $root_pkgs{$provider};
				$visit->($dp, $dep, 1);
			}
		}
	};
	for my $pname (keys %package) {
		my $val = $cfg{"PACKAGE_$pname"};
		if (defined $val && ($val eq 'y' || $val eq 'm')) {
			next if $kernel_track && !is_kernel_track_package($package{$pname});
			$active_pkg{$pname} = 1;
		}
	}

	# A frozen output can share a recipe with a daily output (e.g. libzstd
	# and zstd). Only the latter needs the source's build dependencies.
	my (%covered, %split);
	for my $path (keys %$m2) {
		$split{$path} = $root_only && $path =~ m{^package/(?:feeds/packages/gcc|libs/glibc|libs/zlib)$};
		for my $name (keys %{$m2->{$path}}) {
			$covered{$name} = 1 if $package{$name} && 'package/'.$package{$name}{src}{path} eq $path;
		}
	}
	for my $name (keys %package) {
		my $path = 'package/'.$package{$name}{src}{path};
		$covered{$name} = 1 if $split{$path} || ($root_only && $m2->{$path}
			&& $path eq 'package/feeds/packages/zstd' && $name eq 'libzstd-dev');
	}

	my %profile = %cfg;
	my %roots = %active_pkg;
	my %requested;
	for my $name (split ' ', $extra_packages) {
		my $dp = $package{$name} || resolve_native_dep_pkg($name, \%roots);
		die "Unknown requested native package '$name'\n" unless $dp;
		$requested{$dp->{name}} = 1 unless $roots{$dp->{name}};
	}

	# Recompute from the same roots after projecting the previous result
	# into CONFIG_PACKAGE_*. An append-only walk cannot retract !PACKAGE_x
	# dependencies when x is activated later in another source.
	my %previous = %requested;
	my %seen;
	while (1) {
		my $state = join(' ', sort keys %previous);
		$seen{$state} = 1;
		%cfg = %profile;
		unless ($kernel_track) {
			$cfg{"PACKAGE_$_"} = 'm' for grep { defined $package{$_} } keys %previous;
		}
		%active_pkg = (%roots, %requested);
		%extra_pkg = %requested;
		my @queue = sort keys %active_pkg;
		my %pending;
		my $activate = sub {
			my ($name) = @_;
			return if $active_pkg{$name};
			$active_pkg{$name} = $extra_pkg{$name} = 1;
			push @queue, $name;
		};
		my $visit = sub {
			my ($dp, $dep, $native) = @_;
			# Give concrete selections priority over a virtual default,
			# even when their source sorts after the requesting source.
			if (!$active_pkg{$dp->{name}} && @{$vpackage{$dep} || []} > 1 && !$kernel_pkgs{$dep}) {
				$pending{$dep} ||= $native || 0;
				return;
			}
			$activate->($dp->{name});
			if ($native && !$kernel_pkgs{$dp->{name}}) {
				$activate->($_->{name}) for $kernel_runtime_deps->($dp->{name});
			}
		};
		while (@queue || keys %pending) {
			unless (@queue) {
				my ($dep) = sort keys %pending;
				my $native = delete $pending{$dep};
				my $dp = resolve_native_dep_pkg($dep, \%active_pkg);
				$activate->($dp->{name});
				if ($native && !$kernel_pkgs{$dp->{name}}) {
					$activate->($_->{name}) for $kernel_runtime_deps->($dp->{name});
				}
				next;
			}
			my $pname = shift @queue;
			if ($kernel_pkgs{$pname}) {
				$activate->($_->{name}) for $kernel_runtime_deps->($pname);
				next;
			}
			my $pkg = $package{$pname};
			next unless $pkg;
			$each_native_dep->($visit, undef, $pkg->{src}, $pkg) unless $covered{$pname};

			# Kconfig already selected the profile's runtime dependencies.
			# Follow those of extra outputs and newly enabled branches.
			for my $raw_dep (@{$pkg->{depends} || []}) {
				next if $raw_dep =~ /@/;
				my $dep = $raw_dep;
				$dep =~ s/\+//g;
				my $cond = $dep =~ s/^(.+):// ? $1 : '';
				next unless $extra_pkg{$pname} || $pkg->{native_runtime_packages}{$raw_dep}
					|| ($cond ne '' && !eval_config_expr($cond, \%profile));
				next if $cond ne '' && !eval_config_expr($cond, \%cfg);
				my $dp = resolve_native_dep_pkg($dep, \%active_pkg);
				$visit->($dp, $dep) if $dp;
			}
		}
		my $next = join(' ', sort keys %extra_pkg);
		last if $state eq $next || $kernel_track;
		if ($seen{$next}) {
			my @diff = (grep { !$previous{$_} } keys %extra_pkg);
			push @diff, grep { !$extra_pkg{$_} } keys %previous;
			die "Unstable native package conditions: " . join(' ', sort @diff) . "\n";
		}
		%previous = %extra_pkg;
	}
	# Export to package targets only. With a pattern rule, "private export"
	# hides the value from the recipe environment on GNU Make 4.4.
	my @projected = sort grep { defined $package{$_} } keys %extra_pkg;
	printf "\$(curdir)/%%: export NATIVE_GRAPH_PACKAGES := %s\n", join(' ', @projected)
		if (@projected || length $extra_packages) && !$kernel_track;

	if ($have_kernel_manifest) {
		my @missing_kernel;
		for my $pname (sort keys %active_pkg) {
			my $pkg = $package{$pname};
			next unless $pkg;
			next if $kernel_pkgs{'linux-image-amd64'} && $pkg->{src}{path} =~ m{^(?:firmware/|boot/grub2$)};
			if (is_kernel_track_package($pkg) && !$kernel_pkgs{$pname}) {
				push @missing_kernel, $pname;
			}
		}
		if (@missing_kernel) {
			die "ERROR: Track 1 kernel manifest missing required signed package(s): "
				. join(', ', @missing_kernel) . "\n";
		}
	}

	my $line = "";
	my @kernel_satisfied_dirs;
	my (@m2_satisfied_dirs, @toolchain_packages);
	foreach my $srcname (sort {uc($a) cmp uc($b)} keys %srcpackage) {
		my $src = $srcpackage{$srcname};
		my $variant_default;
		my @variants;
		my %variant_active;
		my %deplines = ('' => {});
		my %extra_for_src;
		my ($has_track1_active, $has_track2_active) = (0, 0);
		my ($emit_y, $emit_m) = (0, 0);

		# A source may also produce daily APKs outside its M2 selection.
		my $path = 'package/' . $src->{path};
		my @outputs = map { $_->{name} } grep { !$_->{buildonly} } @{$src->{packages}};
		# These sources split a single installation. Select the userspace
		# outputs after resolving native build dependencies (e.g. libc-static).
		# zstd retains its separate daily CLI build.
		my @active_outputs = grep { $active_pkg{$_} } @outputs;
		my $satisfied = $m2->{$path} && @outputs
			&& !(grep { !$covered{$_} } (@active_outputs ? @active_outputs : @outputs));
		if ($split{$path}) {
			push @toolchain_packages, grep { !$m2->{$path}{$_} } @active_outputs;
		}
		push @m2_satisfied_dirs, $src->{path} if $satisfied;
		# Bootstrap headers are rebuilt in the daily workspace, including on
		# an explicit compile target with no Kconfig selection.
		if ($bootstrap->{$path} && @outputs && !grep { !$bootstrap->{$path}{$_} } @outputs) {
			printf "\$(curdir)/%s/compile: private export NATIVE_SELECT_PACKAGES := %s\n",
				$src->{path}, join(' ', sort @outputs);
		}

		my $add_native_edge = sub {
			my ($dp) = @_;
			my @deps = $kernel_runtime_deps->($dp->{name});
			push @deps, $dp unless $kernel_pkgs{$dp->{name}};
			for my $dep (@deps) {
				next if $srcname eq $dep->{src}{name};
				$deplines{''}{$dep->{src}{path}}++;
			}
		};

		foreach my $pkg (@{$src->{packages}}) {
			if ($pkg->{variant}) {
				if (!defined($variant_default) or $pkg->{variant_default}) {
					$variant_default = $pkg->{variant};
				}
				push @variants, $pkg->{variant} unless exists $variant_active{$pkg->{variant}};
				$variant_active{$pkg->{variant}} ||= 0;
			}
			next if $pkg->{buildonly};

			if ($active_pkg{$pkg->{name}}) {
				if ($kernel_pkgs{$pkg->{name}}) {
					$has_track1_active = 1;
					next;
				}
				$has_track2_active = 1;
				my $cfg_val = $cfg{"PACKAGE_$pkg->{name}"} // '';
				if ($cfg_val eq 'y') {
					$emit_y = 1;
				} else {
					$emit_m = 1;
				}
				$extra_for_src{$pkg->{name}} = 1 if $extra_pkg{$pkg->{name}};
				$variant_active{$pkg->{variant}} = 1 if $pkg->{variant};

				foreach my $raw_dep (@{$pkg->{depends}}) {
					next if ($raw_dep =~ /@/);
					my $dep = $raw_dep;
					my $condition = '';
					$dep =~ s/\+//g;
					if ($dep =~ /^(.+):(.+)/) {
						$condition = $1;
						$dep = $2;
					}
					next if $condition ne '' && !eval_config_expr($condition, \%cfg);

					my $vpkg_dep = $vpackage{$dep};
					unless (defined $vpkg_dep) {
						warn sprintf "WARNING: Makefile '%s' has a dependency on '%s', which does not exist\n",
							$src->{makefile}, $dep;
						next;
					}

					# A selected sibling satisfies the dependency even though
					# it needs no compile edge to its own source.
					my @vdeps = @{$vpkg_dep};
					@vdeps = grep { is_kernel_track_package($_) && $active_pkg{$_->{name}} } @vdeps if $kernel_track;
					my @selected_vdeps = grep { $active_pkg{$_->{name}} } @vdeps;
					@vdeps = @selected_vdeps if @selected_vdeps;

					foreach my $vdep (@vdeps) {
						next if $srcname eq $vdep->{src}{name} || $kernel_pkgs{$vdep->{name}};
						$deplines{''}{$vdep->{src}{path}}++;
					}
				}

				$each_native_dep->($add_native_edge, $src, $pkg) unless $covered{$pkg->{name}};
			}

			my $config = sprintf '$(CONFIG_PACKAGE_%s)', $pkg->{name};
			$pkg->{prereq} and printf "prereq-%s += %s\n", $config, $src->{path};
		}

		$each_native_dep->($add_native_edge, $src, $src) unless $satisfied;

		if ($has_track1_active && !$has_track2_active) {
			push @kernel_satisfied_dirs, $src->{path};
			printf "package- += %s\n", $src->{path};
		} elsif ($emit_y || $emit_m) {
			$compile_roots{$src->{path}} = 1;
			printf "package-y += %s\n", $src->{path} if $emit_y;
			printf "package-m += %s\n", $src->{path} if $emit_m && !$emit_y;
		} else {
			printf "package- += %s\n", $src->{path};
		}

		if (keys %extra_for_src) {
			printf "\$(curdir)/%s/native-extra-pkgs += %s\n",
				$src->{path}, join(' ', sort keys %extra_for_src);
		}
		printf "NATIVE_BUILD_RECEIPT_DIRS += %s\n", $src->{path} if $src->{native_build_receipt};

		foreach my $variant (@variants) {
			if ($variant_active{$variant}) {
				printf "\$(curdir)/%s/variants += %s\n", $src->{path}, $variant;
			}
		}

		if (defined($variant_default)) {
			printf "\$(curdir)/%s/default-variant := %s\n", $src->{path}, $variant_default;
		}

		if ($src->{parallel_variants}) {
			printf "\$(curdir)/%s/parallel-variants := 1\n", $src->{path};
		}

		if (@{$src->{buildtypes}} > 0) {
			printf "buildtypes-%s = %s\n", $src->{path}, join(' ', @{$src->{buildtypes}});
		}

		foreach my $type ('', @{$src->{buildtypes}}) {
			my $suffix = '';
			$suffix = "/$type" if $type;
			next unless $src->{"builddepends$suffix"};
			defined $deplines{$suffix} or $deplines{$suffix} = {};

			foreach my $dep (@{$src->{"builddepends$suffix"}}) {
				my $depsuffix = "";
				my $deptype = "";
				my $condition;

				if ($dep =~ /^(.+):(.+)/) {
					$condition = $1;
					$dep = $2;
				}
				next if defined($condition) && $condition ne '' && !eval_config_expr($condition, \%cfg);
				if ($dep =~ /^(.+)\/(.+)/) {
					$dep = $1;
					$deptype = $2;
					$depsuffix = "/$2";
				}

				next if $srcname.$suffix eq $dep.$depsuffix;

				my $src_dep = $srcpackage{$dep};
				unless (defined($src_dep) && (!$deptype || grep { $_ eq $deptype } @{$src_dep->{buildtypes}})) {
					push @diagnostics, [$src, $suffix, 'build', $dep.$depsuffix];
					next;
				}

				$deplines{$suffix}{$src_dep->{path}.$depsuffix}++;
			}
		}

		foreach my $suffix (sort keys %deplines) {
			my @edges = keys %{$deplines{$suffix}};
			if (@edges) {
				$compile_edges{$src->{path}.$suffix} = \@edges;
				my $depline = join(' ', sort map { sprintf '$(curdir)/%s/compile', $_ } @edges);
				$line .= sprintf "\$(curdir)/%s/compile += %s\n", $src->{path}.$suffix, $depline;
			}
		}
	}

	# Scope the map like NATIVE_GRAPH_PACKAGES. An empty export also tells
	# recursive package makes that no lookup in .packagedeps is necessary.
	printf "\$(curdir)/%%: export NATIVE_GRAPH_PROVIDERS :=%s\n",
		join('', map { " $_=$providers{$_}" } sort keys %providers) unless $kernel_track;

	my %satisfied = map { $_ => 1 } (@m2_satisfied_dirs, @kernel_satisfied_dirs);
	my %reachable;
	my @queue = keys %compile_roots;
	while (@queue) {
		my $node = pop @queue;
		next if $satisfied{$node} || $reachable{$node}++;
		push @queue, @{$compile_edges{$node} || []};
	}
	for my $issue (@diagnostics) {
		my ($src, $suffix, $kind, $dep) = @$issue;
		my $severity = $reachable{$src->{path}.$suffix} ? 'WARNING' : 'INACTIVE';
		warn sprintf "%s: Makefile '%s' has a %s dependency on '%s', which does not exist\n",
			$severity, $src->{makefile}, $kind, $dep;
	}

	if (@toolchain_packages) {
		printf "NATIVE_TOOLCHAIN_PACKAGES := %s\n", join(' ', sort @toolchain_packages);
	}
	if (@m2_satisfied_dirs) {
		printf "NATIVE_M2_SATISFIED_BUILDDIRS := %s\n", join(' ', sort @m2_satisfied_dirs);
	}
	if (@kernel_satisfied_dirs) {
		printf "NATIVE_KERNEL_SATISFIED_BUILDDIRS := %s\n", join(' ', sort @kernel_satisfied_dirs);
	}
	if ($line ne "") {
		print "\n$line";
	}
}

sub gen_package_mk() {
	return gen_package_mk_selective() if $selective;
	my $line;

	parse_make_metadata();
	foreach my $srcname (sort {uc($a) cmp uc($b)} keys %srcpackage) {
		my $src = $srcpackage{$srcname};
		my $variant_default;
		my @variants;
		my %variant_config;
		my %deplines = ('' => {});

		foreach my $pkg (@{$src->{packages}}) {
			foreach my $dep (@{$pkg->{depends}}) {
				next if ($dep =~ /@/);

				my $condition;

				$dep =~ s/\+//g;
				if ($dep =~ /^(.+):(.+)/) {
					$condition = $1;
					$dep = $2;
				}

				my $vpkg_dep = $vpackage{$dep};
				unless (defined $vpkg_dep) {
					warn sprintf "WARNING: Makefile '%s' has a dependency on '%s', which does not exist\n",
						$src->{makefile}, $dep;
					next;
				}

				# Filter out self-depends
				my @vdeps = grep { $srcname ne $_->{src}{name} } @{$vpkg_dep};

				foreach my $vdep (@vdeps) {
					my $depstr = sprintf '$(curdir)/%s/compile', $vdep->{src}{path};
					if (@vdeps > 1) {
						$depstr = sprintf '$(if $(CONFIG_PACKAGE_%s),%s)', $vdep->{name}, $depstr;
					}
					my $depline = get_conditional_dep($condition, $depstr);
					if ($depline) {
						$deplines{''}{$depline}++;
					}
				}
			}

			my $config = '';
			$config = sprintf '$(CONFIG_PACKAGE_%s)', $pkg->{name} unless $pkg->{buildonly};

			$pkg->{prereq} and printf "prereq-%s += %s\n", $config, $src->{path};

			next if $pkg->{buildonly};

			printf "package-%s += %s\n", $config, $src->{path};

			if ($pkg->{variant}) {
				if (!defined($variant_default) or $pkg->{variant_default}) {
					$variant_default = $pkg->{variant};
				}
				push @variants, $pkg->{variant} unless defined $variant_config{$pkg->{variant}};
				$variant_config{$pkg->{variant}} .= $config;
			}
		}

		foreach my $variant (@variants) {
			printf "\$(curdir)/%s/variants += \$(if %s,%s)\n", $src->{path}, $variant_config{$variant}, $variant;
		}

		if (defined($variant_default)) {
			printf "\$(curdir)/%s/default-variant := %s\n", $src->{path}, $variant_default;
		}

		if ($src->{parallel_variants}) {
			printf "\$(curdir)/%s/parallel-variants := 1\n", $src->{path};
		}

		unless (grep {!$_->{buildonly}} @{$src->{packages}}) {
			printf "package- += %s\n", $src->{path};
		}

		if (@{$src->{buildtypes}} > 0) {
			printf "buildtypes-%s = %s\n", $src->{path}, join(' ', @{$src->{buildtypes}});
		}

		foreach my $type ('', @{$src->{buildtypes}}) {
			my $suffix = '';

			$suffix = "/$type" if $type;

			next unless $src->{"builddepends$suffix"};

			defined $deplines{$suffix} or $deplines{$suffix} = {};

			foreach my $dep (@{$src->{"builddepends$suffix"}}) {
				my $depsuffix = "";
				my $deptype = "";
				my $condition;

				if ($dep =~ /^(.+):(.+)/) {
					$condition = $1;
					$dep = $2;
				}
				if ($dep =~ /^(.+)\/(.+)/) {
					$dep = $1;
					$deptype = $2;
					$depsuffix = "/$2";
				}

				next if $srcname.$suffix eq $dep.$depsuffix;

				my $src_dep = $srcpackage{$dep};
				unless (defined($src_dep) && (!$deptype || grep { $_ eq $deptype } @{$src_dep->{buildtypes}})) {
					warn sprintf "WARNING: Makefile '%s' has a build dependency on '%s', which does not exist\n",
						$src->{makefile}, $dep.$depsuffix;
					next;
				}

				my $depstr = sprintf '$(curdir)/%s/compile', $src_dep->{path}.$depsuffix;
				my $depline = get_conditional_dep($condition, $depstr);
				if ($depline) {
					$deplines{$suffix}{$depline}++;
				}
			}
		}

		foreach my $suffix (sort keys %deplines) {
			my $depline = join(" ", sort keys %{$deplines{$suffix}});
			if ($depline) {
				$line .= sprintf "\$(curdir)/%s/compile += %s\n", $src->{path}.$suffix, $depline;
			}
		}
	}

	if ($line ne "") {
		print "\n$line";
	}
}

sub gen_package_source() {
	parse_package_metadata($ARGV[0]) or exit 1;
	foreach my $name (sort {uc($a) cmp uc($b)} keys %package) {
		my $pkg = $package{$name};
		if ($pkg->{name} && $pkg->{source}) {
			print "$pkg->{name}: ";
			print "$pkg->{source}\n";
		}
	}
}

sub gen_package_auxiliary() {
	parse_package_metadata($ARGV[0]) or exit 1;
	my %virtual_providers;
	foreach my $name (sort {uc($a) cmp uc($b)} keys %package) {
		my $pkg = $package{$name};
		if ($pkg->{name} && $pkg->{repository}) {
			print "Package/$name/subdir = $pkg->{repository}\n";
		}
		my %depends;
		foreach my $dep (@{$pkg->{depends} || []}) {
			next unless $dep =~ m!^\+?(?:([^:]+):)?([^@]+)$!;
			my ($condition, $depname) = ($1, $2);
			$depends{get_conditional_dep($condition, $depname)}++;
		}
		my @depends = sort keys %depends;
		if (my $key = $pkg->{native_runtime_config}) {
			die "Invalid native package list symbol '$key'\n" unless $key =~ /^[A-Za-z0-9_.-]+$/;
			push @depends, "\$(patsubst +%,%,\$(call qstrip,\$(CONFIG_$key)))";
		}
		if (@depends > 0) {
			print "Package/$name/depends = @depends\n";
		}
		foreach my $n (@{$pkg->{provides} || []}) {
			next if $n eq $name || $package{$n};
			push @{$virtual_providers{$n}}, $name;
		}
	}
	foreach my $alias (sort {uc($a) cmp uc($b)} keys %virtual_providers) {
		my %seen;
		my @provs = grep { !$seen{$_}++ } sort @{$virtual_providers{$alias}};
		my @exprs = map { "\$(if \$(CONFIG_PACKAGE_$_),$_ \$(Package/$_/depends))" } @provs;
		print "Package/$alias/depends = @exprs\n";
	}
}

sub gen_package_license($) {
	my $level = shift;
	parse_package_metadata($ARGV[0]) or exit 1;
	foreach my $name (sort {uc($a) cmp uc($b)} keys %package) {
		my $pkg = $package{$name};
		if ($pkg->{name}) {
			if ($pkg->{license}) {
				print "$pkg->{name}: ";
				print "$pkg->{license}\n";
				if ($pkg->{licensefiles} && $level == 0) {
					print "\tFiles: $pkg->{licensefiles}\n";
				}
			} else {
				if ($level == 1) {
					print "$pkg->{name}: Missing license! ";
					print "Please fix $pkg->{src}{makefile}\n";
				}
			}
		}
	}
}

sub gen_version_filtered_list() {
	foreach my $item (version_filter_list(@ARGV)) {
		print "$item\n";
	}
}

sub gen_usergroup_list() {
	parse_package_metadata($ARGV[0]) or exit 1;
	for my $name (keys %usernames) {
		print "user $name $usernames{$name}{id} $usernames{$name}{makefile}\n";
	}
	for my $name (keys %groupnames) {
		print "group $name $groupnames{$name}{id} $groupnames{$name}{makefile}\n";
	}
}

sub gen_package_manifest_json() {
	my $json;
	parse_package_metadata($ARGV[0]) or exit 1;
	foreach my $name (sort {uc($a) cmp uc($b)} keys %package) {
		my %depends;
		my $pkg = $package{$name};
		foreach my $dep (@{$pkg->{depends} || []}) {
			if ($dep =~ m!^\+?(?:[^:]+:)?([^@]+)$!) {
				$depends{$1}++;
			}
		}
		my @depends = sort keys %depends;
		my $pkg_deps = join ' ', map { qq/"$_",/ } @depends;
		$pkg_deps =~ s/\,$//;

		my $pkg_maintainer = join ' ', map { qq/"$_",/ } @{$pkg->{maintainer} || []};
		$pkg_maintainer =~ s/\,$//;

		$json = <<"END_JSON";
${json}{
"name":"$name",
"version":"$pkg->{version}",
"category":"$pkg->{category}",
"license":"$pkg->{license}",
"cpe_id":"$pkg->{cpe_id}",
"maintainer": [$pkg_maintainer],
"depends":[$pkg_deps]},
END_JSON
	}

	$json =~ s/[\n\r]//g;
	$json =~ s/\,$//;
	print "[$json]";
}

sub image_manifest_licenses($)
{
	my %licenses;
	my $file = shift;

	defined $file or return;
	open FILE, "<$file" or die "Cannot open '$file': $!\n";
	my $packages = JSON::PP->new->decode(do { local $/; <FILE> });
	close FILE;

	foreach my $pkg (@$packages) {
		$licenses{$pkg->{name}} = $pkg->{license} // "";
	}

	return %licenses;
}

sub image_manifest_packages($)
{
	my %packages;
	my $imgmanifest = shift;

	open FILE, "<$imgmanifest" or return;
	while (<FILE>) {
		/^(.+?) - (.+)$/ and $packages{$1} = $2;
	}
	close FILE;

	return %packages;
}

sub cyclonedx_licenses($)
{
	my $license = shift;

	defined $license or return;
	$license =~ /\s(AND|OR|WITH)\s/ and return { "expression" => $license };

	return map { { "license" => { "name" => $_ } } } split(/\s+/, $license);
}

sub cyclonedx_version($$)
{
	my ($name, $version) = @_;
	return $version unless $version;

	# Separately versioned kmods append their source version to the kernel
	# version, using a dot or a plus sign depending on the OpenWrt release.
	return $version if $name =~ /^kmod-/ and
		$version =~ /^\d+\.\d+(?:\.\d+(?:[-_]rc\d+)?|[-_]rc\d+)[.+]/;

	$version =~ s/-r\d+$//;
	return $1 if $name =~ /^(kernel|kmod-)/ and $version =~ /^(\d+\.\d+\.\d+)/;
	return $version;
}

sub dump_cyclonedxsbom_json {
	my (@components) = @_;

	my $json = JSON::PP->new->canonical(1);
	my $epoch = $ENV{SOURCE_DATE_EPOCH};
	my $timestamp;

	if (defined($epoch) && $epoch ne '') {
		$epoch =~ /^\d+$/ or die "SOURCE_DATE_EPOCH is not a number\n";
		$timestamp = gmtime($epoch)->datetime . 'Z';
	} else {
		$timestamp = gmtime->datetime . 'Z';
	}

	my $digest = md5_hex($timestamp . $json->encode([@components]));
	my $uuid = sprintf(
	    "%s-%s-3%s-%x%s-%s",
	    substr($digest, 0, 8), substr($digest, 8, 4),
	    substr($digest, 13, 3),
	    (hex(substr($digest, 16, 1)) & 0x3) | 0x8, substr($digest, 17, 3),
	    substr($digest, 20, 12)
	);

	my $cyclonedx = {
		bomFormat => "CycloneDX",
		specVersion => "1.4",
		serialNumber => "urn:uuid:$uuid",
		version => 1,
		metadata => {
			timestamp => $timestamp,
		},
		"components" => [@components],
	};

	return $json->encode($cyclonedx);
}

sub gen_image_cyclonedxsbom() {
	my $pkginfo = shift @ARGV;
	my $imgmanifest = shift @ARGV;
	my $imglicenses = shift @ARGV;
	my @components;
	my %image_packages;
	my %image_licenses;

	%image_packages = image_manifest_packages($imgmanifest);
	%image_packages or exit 1;
	%image_licenses = image_manifest_licenses($imglicenses);
	parse_package_metadata($pkginfo) or exit 1;

	$package{"kernel"} = {
		license => "GPL-2.0",
		cpe_id  => "cpe:/o:linux:linux_kernel",
		name    => "kernel",
		category  => "operating-system",
	};

	my %abimap = package_abi_names();

	foreach my $name (sort {uc($a) cmp uc($b)} keys %image_packages) {
		my $pkg = $package{$name};
		if (!$pkg) {
			$pkg = $package{$abimap{$name}};
			next if !$pkg;
		}
		$pkg->{license} = $image_licenses{$name} if defined $image_licenses{$name};

		my @licenses = cyclonedx_licenses($pkg->{license});
		my $type;
		if ($pkg->{category}) {
			my $category = $pkg->{category};
			my %cat_type = (
				"operating-system"        => "operating-system",
				"Firmware"        => "firmware",
				"Libraries"       => "library"
			);

			if ($cat_type{$category}) {
				$type = $cat_type{$category};
			} else {
				$type = "application";
			}
		}

		my $version = cyclonedx_version($name, $image_packages{$name} || $pkg->{version});

		push @components, {
			name => $pkg->{name},
			version => $version,
			@licenses > 0 ? (licenses => [ @licenses ]) : (),
			$pkg->{cpe_id} ? (cpe => $pkg->{cpe_id}.":".$version) : (),
			$type ? (type => $type) : (),
			$version ? (version => $version) : (),
		};
	}

	print dump_cyclonedxsbom_json(@components);
}

sub gen_package_cyclonedxsbom() {
	my $pkgmanifest = shift @ARGV;
	my @components;
	my %mpkgs;

	%mpkgs = parse_package_manifest_metadata($pkgmanifest);
	%mpkgs or exit 1;

	foreach my $name (sort {uc($a) cmp uc($b)} keys %mpkgs) {
		my $pkg = $mpkgs{$name};

		my @licenses = cyclonedx_licenses($pkg->{license});

		my $type;
		if ($pkg->{section}) {
			my $section = $pkg->{section};
			my %section_type = (
				"firmware" => "firmware",
				"libs" => "library"
			);

			if ($section_type{$section}) {
				$type = $section_type{$section};
			} else {
				$type = "application";
			}
		}

		my $version = cyclonedx_version($name, $pkg->{version});

		push @components, {
			name => $name,
			version => $version,
			@licenses > 0 ? (licenses => [ @licenses ]) : (),
			$pkg->{cpe_id} ? (cpe => $pkg->{cpe_id}.":".$version) : (),
			$type ? (type => $type) : (),
			$version ? (version => $version) : (),
		};
	}

	print dump_cyclonedxsbom_json(@components);
}

sub parse_command() {
	GetOptions(
		"ignore=s" => \@ignore,
		"selective!" => \$selective,
		"kernel-track" => \$kernel_track,
		"config=s" => \$config_file,
		"kernel-manifest=s" => \$kernel_manifest_file,
		"m2-manifest=s" => \$m2_manifest_file,
		"root-manifest=s" => \$root_manifest_file,
		"repo-metadata=s" => \$repo_metadata_file,
		"extra-packages=s" => \$extra_packages,
	);
	my $cmd = shift @ARGV;
	for ($cmd) {
		/^mk$/ and return gen_package_mk();
		/^kernel-selection$/ and return gen_kernel_selection();
		/^config$/ and return gen_package_config();
		/^kconfig/ and return gen_kconfig_overrides();
		/^source$/ and return gen_package_source();
		/^pkgaux$/ and return gen_package_auxiliary();
		/^pkgmanifestjson$/ and return gen_package_manifest_json();
		/^imgcyclonedxsbom$/ and return gen_image_cyclonedxsbom();
		/^pkgcyclonedxsbom$/ and return gen_package_cyclonedxsbom();
		/^license$/ and return gen_package_license(0);
		/^licensefull$/ and return gen_package_license(1);
		/^usergroup$/ and return gen_usergroup_list();
		/^version_filter$/ and return gen_version_filtered_list();
	}
	die <<EOF
Available Commands:
	$0 mk [file]					Package metadata in makefile format
	$0 config [file] 				Package metadata in Kconfig format
	$0 kconfig [file] [config] [patchver]	Kernel config overrides
	$0 source [file] 				Package source file information
	$0 pkgaux [file]				Package auxiliary variables in makefile format
	$0 pkgmanifestjson [file]			Package manifests in JSON format
	$0 imgcyclonedxsbom <file> [manifest] [licenses]	Image package manifest in CycloneDX SBOM JSON format
	$0 pkgcyclonedxsbom <file>			Package manifest in CycloneDX SBOM JSON format
	$0 license [file] 				Package license information
	$0 licensefull [file] 			Package license information (full list)
	$0 usergroup [file]				Package usergroup allocation list
	$0 version_filter [patchver] [list...]	Filter list of version tagged strings

Options:
	--ignore <name>				Ignore the source package <name>
EOF
}

parse_command();
