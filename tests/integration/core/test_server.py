import pytest
from plugins.file import File
from plugins.parse_file import ParseFile
from plugins.systemd import Systemd

# =============================================================================
# server Feature - MOTD Scripts
# =============================================================================


@pytest.mark.testcov(
    [
        "GL-TESTCOV-server-config-update-motd-hostname",
        "GL-TESTCOV-server-config-update-motd-line-001",
        "GL-TESTCOV-server-config-update-motd-uname",
        "GL-TESTCOV-server-config-update-motd-load",
        "GL-TESTCOV-server-config-update-motd-free",
        "GL-TESTCOV-server-config-update-motd-network",
        "GL-TESTCOV-server-config-update-motd-line-002",
        "GL-TESTCOV-server-config-update-motd-logo",
        "GL-TESTCOV-server-config-update-motd-needrestart",
        "GL-TESTCOV-server-config-update-motd-unattended-upgrades",
    ]
)
@pytest.mark.feature("server")
def test_server_motd_scripts_exist(file: File):
    """Test that MOTD scripts exist"""
    motd_scripts = [
        "/etc/update-motd.d/05-logo",
        "/etc/update-motd.d/10-hostname",
        "/etc/update-motd.d/20-uname",
        "/etc/update-motd.d/30-load",
        "/etc/update-motd.d/40-free",
        "/etc/update-motd.d/45-line",
        "/etc/update-motd.d/50-network",
        "/etc/update-motd.d/55-line",
        "/etc/update-motd.d/92-unattended-upgrades",
        "/etc/update-motd.d/95-needrestart",
    ]

    missing = [script for script in motd_scripts if not file.exists(script)]
    assert not missing, f"Missing MOTD scripts: {', '.join(missing)}"


# =============================================================================
# server Feature - Filesystem overrides
# =============================================================================


@pytest.mark.testcov(
    [
        "GL-TESTCOV-server-config-service-systemd-growfs-override",
    ]
)
@pytest.mark.feature("server")
def test_server_systemd_growfs_override_exists(file: File):
    """Test that systemd-growfs service override exists"""
    # The growfs service might be in different paths
    paths = [
        "/etc/systemd/system/systemd-growfs@.service.d/override.conf",
        "/etc/systemd/system/systemd-growfs-root.service.d/override.conf",
    ]
    exists = any(file.exists(path) for path in paths)
    assert exists, f"systemd-growfs override not found in any of: {', '.join(paths)}"


# =============================================================================
# server Feature - Network & Resolved Configuration
# =============================================================================


@pytest.mark.testcov(
    [
        "GL-TESTCOV-server-config-service-systemd-networkd-wait-online-any",
    ]
)
@pytest.mark.feature("server")
def test_server_systemd_networkd_wait_online_override_exists(file: File):
    """Test that systemd-networkd-wait-online service override exists"""
    assert file.exists(
        "/etc/systemd/system/systemd-networkd-wait-online.service.d/any.conf"
    )


@pytest.mark.testcov(
    [
        "GL-TESTCOV-server-config-service-systemd-resolved-wait-for-networkd",
    ]
)
@pytest.mark.feature("server")
def test_server_systemd_resolved_networkd_dependency_exists(file: File):
    """Test that systemd-resolved has networkd dependency override"""
    assert file.exists(
        "/etc/systemd/system/systemd-resolved.service.d/wait-for-networkd.conf"
    )


@pytest.mark.testcov(
    [
        "GL-TESTCOV-server-config-resolved-llmnr-disable",
    ]
)
@pytest.mark.feature("server")
def test_server_systemd_resolved_llmn_config_exists(file: File):
    """Test that systemd-resolved LLMNR configuration exists"""
    assert file.exists(
        "/etc/systemd/resolved.conf.d/00-disable-llmnr.conf"
    ), "systemd-resolved LLMNR configuration should exist"


@pytest.mark.testcov(
    [
        "GL-TESTCOV-server-config-resolved-llmnr-disable",
    ]
)
@pytest.mark.feature("server")
def test_server_systemd_resolved_llmnr_disabled(parse_file: ParseFile):
    """Test that LLMNR is disabled in systemd-resolved"""

    lines = parse_file.lines("/etc/systemd/resolved.conf.d/00-disable-llmnr.conf")
    assert "LLMNR=no" in lines, "LLMNR should be disabled in systemd-resolved"


@pytest.mark.testcov(
    [
        "GL-TESTCOV-server-config-resolved-mdns-disable",
    ]
)
@pytest.mark.feature("server")
def test_server_systemd_resolved_mdns_config_exists(file: File):
    """Test that systemd-resolved mDNS configuration exists"""
    assert file.exists(
        "/etc/systemd/resolved.conf.d/01-disable-mdns.conf"
    ), "systemd-resolved mDNS configuration should exist"


@pytest.mark.testcov(
    [
        "GL-TESTCOV-server-config-resolved-mdns-disable",
    ]
)
@pytest.mark.feature("server")
def test_server_systemd_resolved_mdns_disabled(parse_file: ParseFile):
    """Test that mDNS is disabled in systemd-resolved"""
    lines = parse_file.lines("/etc/systemd/resolved.conf.d/01-disable-mdns.conf")
    assert (
        "MulticastDNS=no" in lines
    ), "MulticastDNS should be disabled in systemd-resolved"


@pytest.mark.testcov(
    [
        "GL-TESTCOV-server-config-network-server",
    ]
)
@pytest.mark.feature("server")
def test_server_systemd_networkd_server_config_exists(parse_file: ParseFile):
    """Test that Foreign Routing is disabled in Networkd configuration"""
    lines = parse_file.lines("/etc/systemd/networkd.conf.d/00-gardenlinux-server.conf")
    assert (
        "ManageForeignRoutingPolicyRules=no" in lines
    ), "Foreign Routing Policy Rules should be disabled in Networkd"
    assert (
        "ManageForeignRoutes=no" in lines
    ), "Foreign Routes should be disabled in Networkd"


@pytest.mark.testcov(
    [
        "GL-TESTCOV-server-config-network-server",
    ]
)
@pytest.mark.feature("server")
def test_server_systemd_networkd_foreign_routing_disabled(parse_file: ParseFile):
    """Test that Foreign Routing is disabled in Networkd configuration"""
    lines = parse_file.lines("/etc/systemd/networkd.conf.d/00-gardenlinux-server.conf")
    assert (
        "ManageForeignRoutingPolicyRules=no" in lines
    ), "Foreign Routing Policy Rules should be disabled in Networkd"
    assert (
        "ManageForeignRoutes=no" in lines
    ), "Foreign Routes should be disabled in Networkd"


@pytest.mark.testcov(
    [
        "GL-TESTCOV-server-config-resolv-conf-link",
    ]
)
@pytest.mark.feature("server")
@pytest.mark.booted(reason="Resolv.conf does not exist in chroot")
def test_server_resolv_conf_stub_link(file: File):
    """Test that resolv.conf is a symlink to stub-resolv.conf"""
    assert file.is_symlink(
        "/etc/resolv.conf", "/run/systemd/resolve/resolv.conf"
    ), "/etc/resolv.conf should be a symlink to /run/systemd/resolve/resolv.conf"


# =============================================================================
# server Feature - System Configuration
# =============================================================================


@pytest.mark.testcov(
    [
        "GL-TESTCOV-server-config-hosts-permissions",
    ]
)
@pytest.mark.feature("server")
def test_server_hosts_file_permissions(file: File):
    """Test that /etc/hosts has correct permissions"""
    assert file.has_mode(
        "/etc/hosts", "0644"
    ), "/etc/hosts should have 0644 permissions"


@pytest.mark.testcov(
    [
        "GL-TESTCOV-server-config-sudoers-wheel",
    ]
)
@pytest.mark.feature("server and not disaSTIGmedium")
def test_server_sudoers_wheel_exists(file: File):
    """Test that sudoers wheel configuration exists"""
    assert file.exists("/etc/sudoers.d/wheel"), "/etc/sudoers.d/wheel should exist"


@pytest.mark.testcov(
    [
        "GL-TESTCOV-server-config-sudoers-wheel",
    ]
)
@pytest.mark.feature("server and not disaSTIGmedium")
def test_server_sudoers_wheel_content(parse_file: ParseFile):
    """Test that sudoers wheel configuration contains the correct content"""
    lines = parse_file.lines("/etc/sudoers.d/wheel")
    assert (
        "%wheel  ALL=(ALL:ALL) NOPASSWD: ALL" in lines
    ), "sudoers wheel configuration should contain the correct content"


@pytest.mark.testcov(
    [
        "GL-TESTCOV-server-config-sudoers-keepssh",
    ]
)
@pytest.mark.feature("server")
def test_server_sudoers_keepssh_exists(file: File):
    """Test that sudoers keepssh configuration exists"""
    assert file.exists("/etc/sudoers.d/keepssh"), "/etc/sudoers.d/keepssh should exist"


@pytest.mark.testcov(
    [
        "GL-TESTCOV-server-config-sudoers-keepssh",
    ]
)
@pytest.mark.feature("server")
def test_server_sudoers_keepssh_content(parse_file: ParseFile):
    """Test that sudoers keepssh configuration contains the correct content"""
    lines = parse_file.lines("/etc/sudoers.d/keepssh")
    assert (
        "Defaults env_keep+=SSH_AUTH_SOCK" in lines
    ), "sudoers keepssh configuration should contain the correct content"


@pytest.mark.feature("server")
@pytest.mark.root
def test_sudo_secure_path_is_set(parse_file: ParseFile):
    lines = parse_file.lines("/etc/sudoers")
    assert "Defaults secure_path" in lines


# =============================================================================
# server Feature - Additional System Files
# =============================================================================


@pytest.mark.testcov(
    [
        "GL-TESTCOV-server-config-locale-conf",
    ]
)
@pytest.mark.feature("server")
def test_server_locale_conf_exists(file: File):
    """Test that locale.conf exists"""
    assert file.is_regular_file("/etc/locale.conf"), "/etc/locale.conf should exist"


@pytest.mark.testcov(
    [
        "GL-TESTCOV-server-config-locale-conf",
    ]
)
@pytest.mark.feature("server")
def test_server_locale_conf_content(parse_file: ParseFile):
    """Test that locale.conf contains the correct content"""
    lines = parse_file.parse("/etc/locale.conf", format="keyval")
    assert lines["LANG"] == "C.UTF-8", "LANG should be C.UTF-8"
    assert lines["LANGUAGE"] == "en_US:en", "LANGUAGE should be en_US:en"


@pytest.mark.testcov(
    [
        "GL-TESTCOV-server-config-no-init-auditd",
        "GL-TESTCOV-server-config-no-init-dbus",
        "GL-TESTCOV-server-config-no-init-kexec",
        "GL-TESTCOV-server-config-no-init-kexec-load",
        "GL-TESTCOV-server-config-no-init-sudo",
        "GL-TESTCOV-server-config-no-init-sysstat",
        "GL-TESTCOV-server-config-no-init-udev",
    ]
)
@pytest.mark.feature("server")
def test_server_no_init_scripts(file: File):
    """Test that server does not have unnecessary init scripts"""
    init_scripts = [
        "/etc/init.d/auditd",
        "/etc/init.d/dbus",
        "/etc/init.d/kexec",
        "/etc/init.d/kexec-load",
        "/etc/init.d/sudo",
        "/etc/init.d/sysstat",
        "/etc/init.d/udev",
    ]
    existing = [script for script in init_scripts if file.exists(script)]
    assert not existing, f"Unexpected init scripts found: {', '.join(existing)}"


@pytest.mark.testcov(
    [
        "GL-TESTCOV-server-config-no-games",
        "GL-TESTCOV-server-config-no-monit",
        "GL-TESTCOV-server-config-no-pycache",
    ]
)
@pytest.mark.feature("server")
def test_server_no_unnecessary_dirs(file: File):
    """Test that server does not have unnecessary directories"""
    dirs = [
        "/usr/games",
        "/etc/monit",
        "/usr/lib/python*/__pycache__",  # Pattern
    ]
    missing = [dir for dir in dirs if not file.is_dir(dir)]
    assert missing, f"Unnecessary directories found: {', '.join(missing)}"


@pytest.mark.testcov(
    [
        "GL-TESTCOV-server-config-no-runit",
        "GL-TESTCOV-server-config-no-runit-log",
        "GL-TESTCOV-server-config-no-sv",
    ]
)
@pytest.mark.feature("server")
def test_server_no_runit_files(file: File):
    """Test that server does not have runit service manager files"""
    runit_paths = [
        "/etc/runit",
        "/etc/runit/1",
        "/var/log/runit",
        "/etc/sv",
    ]
    existing = [path for path in runit_paths if file.exists(path)]
    assert not existing, f"Unexpected runit files found: {', '.join(existing)}"


@pytest.mark.testcov(
    [
        "GL-TESTCOV-server-config-no-ufw",
    ]
)
@pytest.mark.feature("server")
def test_server_no_ufw(file: File):
    """Test that server does not have UFW firewall"""
    assert not file.exists("/etc/ufw"), "UFW should not be present"


@pytest.mark.testcov(
    [
        "GL-TESTCOV-kvm-config-no-vmlinuz",
        "GL-TESTCOV-kvm-config-no-vmlinuz-old",
        "GL-TESTCOV-server-config-no-vmlinuz",
        "GL-TESTCOV-server-config-no-vmlinuz-old",
    ]
)
@pytest.mark.feature("server")
def test_server_no_vmlinuz_in_root(file: File):
    """Test that server does not have vmlinuz files in root directory"""
    vmlinuz_files = [
        "/vmlinuz",
        "/vmlinuz.old",
    ]
    existing = [f for f in vmlinuz_files if file.exists(f)]
    assert not existing, f"vmlinuz files should not be in root: {', '.join(existing)}"


@pytest.mark.testcov(
    [
        "GL-TESTCOV-server-config-no-dbus-machine-id",
    ]
)
@pytest.mark.feature("server")
def test_server_no_dbus_machine_id(file: File):
    """Test that server does not have static dbus machine-id"""
    # machine-id should be a symlink to /etc/machine-id, not a static file
    if file.exists("/var/lib/dbus/machine-id"):
        assert file.is_symlink(
            "/var/lib/dbus/machine-id"
        ), "/var/lib/dbus/machine-id should be a symlink, not a static file"


@pytest.mark.testcov(
    [
        "GL-TESTCOV-server-config-mount-tmp",
    ]
)
@pytest.mark.feature("server")
def test_server_mount_tmp_exists(file: File):
    """Test that server has tmp mount configuration"""
    assert file.exists("/etc/systemd/system/tmp.mount")


@pytest.mark.testcov(
    [
        "GL-TESTCOV-server-config-mount-tmp-enable",
    ]
)
@pytest.mark.feature("server")
@pytest.mark.booted(reason="Requires systemd")
def test_server_mount_tmp_enabled(systemd: Systemd):
    """Test that server tmp mount is enabled"""
    assert systemd.is_enabled("tmp.mount")


@pytest.mark.testcov(
    [
        "GL-TESTCOV-server-config-mount-tmp-enable",
    ]
)
@pytest.mark.feature("server")
@pytest.mark.booted(reason="No mounts available in chroot")
def test_server_mount_tmp_active(systemd: Systemd):
    """Test that server tmp mount is active"""
    assert systemd.is_active("tmp.mount")


@pytest.mark.testcov(
    [
        "GL-TESTCOV-cloud-config-network-default",
        "GL-TESTCOV-metal-config-network-default",
    ]
)
@pytest.mark.feature("cloud and metal")
def test_server_network_default_config_exists(file: File):
    """Test that server has network default configuration"""
    assert file.exists("/etc/systemd/network/99-default.network")


@pytest.mark.testcov(
    [
        "GL-TESTCOV-server-config-cron-no-e2scrub_all",
    ]
)
@pytest.mark.feature("server")
def test_server_no_e2scrub_all_cron(file: File):
    """Test that server does not have e2scrub_all cron job"""
    assert not file.exists(
        "/etc/cron.d/e2scrub_all"
    ), "e2scrub_all cron job should not exist"


@pytest.mark.testcov(
    [
        "GL-TESTCOV-server-config-kernel-img-conf",
    ]
)
@pytest.mark.feature("server")
def test_server_kernel_img_conf_exists(file: File):
    """Test that server kernel-img.conf exists"""
    assert file.exists("/etc/kernel-img.conf"), "Server kernel-img.conf should exist"


@pytest.mark.testcov(
    [
        "GL-TESTCOV-server-config-kernel-img-conf",
    ]
)
@pytest.mark.feature("server")
def test_server_kernel_img_do_symlinks(parse_file: ParseFile):
    """Test that server kernel-img.conf does disable do_symlinks"""
    config = parse_file.parse("/etc/kernel-img.conf", format="keyval")
    assert (
        config["do_symlinks"] == "no"
    ), "Server kernel-img.conf should have do_symlinks disabled"


@pytest.mark.testcov(
    [
        "GL-TESTCOV-server-config-locale-conf-permissions",
    ]
)
@pytest.mark.feature("server")
def test_server_locale_conf_permissions(file: File):
    """Test that server locale.conf has correct permissions"""
    assert file.has_mode(
        "/etc/locale.conf", "0644"
    ), "locale.conf should have 0644 permissions"


@pytest.mark.testcov(
    [
        "GL-TESTCOV-server-config-locale-link",
    ]
)
@pytest.mark.feature("server")
@pytest.mark.booted(reason="set in exec.config, which is not run in chroot")
def test_server_locale_link(file: File):
    """Test that server locale configuration is properly linked"""
    assert file.is_symlink(
        "/etc/default/locale", "/etc/locale.conf"
    ), "Locale configuration should be a symlink"


@pytest.mark.testcov(
    [
        "GL-TESTCOV-server-config-nsswitch-no-nis",
    ]
)
@pytest.mark.feature("server")
def test_server_nsswitch_no_nis(parse_file: ParseFile):
    """Test that server nsswitch does not use NIS"""
    lines = parse_file.lines("/etc/nsswitch.conf")
    assert "netgroup:" not in lines, "netgroup should not be in nsswitch.conf"


@pytest.mark.testcov(
    [
        "GL-TESTCOV-server-config-skel-bash-permissions",
        "GL-TESTCOV-server-config-skel-profile-permissions",
    ]
)
@pytest.mark.feature("server")
def test_server_skel_file_permissions(file: File):
    """Test that server skel files have correct permissions"""
    skel_files = {
        "/etc/skel/.bashrc": "0640",
        "/etc/skel/.profile": "0640",
    }
    missing = [
        filepath
        for filepath, expected_mode in skel_files.items()
        if not file.has_mode(filepath, expected_mode)
    ]
    assert (
        not missing
    ), f"Skel files should have correct permissions: {', '.join(missing)}"


@pytest.mark.testcov(
    [
        "GL-TESTCOV-server-config-systemd-system-conf-server",
    ]
)
@pytest.mark.feature("server")
def test_server_systemd_system_conf(file: File):
    """Test that server systemd system.conf exists"""
    assert file.exists(
        "/etc/systemd/system.conf.d/00-gardenlinux-server.conf"
    ), "Server systemd system.conf should exist"


@pytest.mark.testcov(
    [
        "GL-TESTCOV-server-config-systemd-system-dbus-socket",
    ]
)
@pytest.mark.feature("server")
def test_server_systemd_dbus_socket(file: File):
    """Test that server has dbus.socket systemd unit"""
    assert file.exists(
        "/usr/lib/systemd/system/dbus.socket"
    ), "Server dbus.socket should exist"


@pytest.mark.testcov(
    [
        "GL-TESTCOV-server-config-systemd-system-dbus-socket",
    ]
)
@pytest.mark.feature("server")
def test_server_systemd_dbus_socket_content(parse_file: ParseFile):
    """Test that server has dbus.socket systemd unit"""
    config = parse_file.parse("/usr/lib/systemd/system/dbus.socket", format="ini")
    assert (
        config["Socket"]["ListenStream"] == "/run/dbus/system_bus_socket"
    ), "Server dbus.socket should listen on /run/dbus/system_bus_socket"


@pytest.mark.testcov(
    [
        "GL-TESTCOV-server-config-update-motd-no-uname",
    ]
)
@pytest.mark.feature("server")
def test_server_no_uname_motd_script(file: File):
    """Test that server does not have uname update-motd script"""
    assert not file.exists(
        "/etc/update-motd.d/10-uname"
    ), "uname motd script should not exist"

@pytest.mark.testcov(
    [
        "GL-TESTCOV-server-systemd-preset-coredumpd",
    ]
)
@pytest.mark.feature("server")
def test_server_systemd_system_preset_coredump(file: File):
    """Test that systemd-networkd-wait-online service override exists"""
    assert file.exists(
        "/etc/systemd/system-preset/10-systemd-coredumpd.preset"
    )
