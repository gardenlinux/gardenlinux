---
title: "Feature: k3s"
description: "A feature that provides packages and configuration for K3s-related workloads."
related_topics:
  - /how-to/custom-feature
  - /reference/features/
  - /explanation/features
github_org: gardenlinux
github_repo: gardenlinux
github_source_path: features/k3s/README.md
github_target_path: docs/reference/features/k3s.md
---

# Feature: k3s

## Description

A feature that provides packages and configuration for K3s-related workloads.

## What it does

Adds Kubernetes networking and storage utilities, configures IPVS modules and dmesg access, disables daily APT jobs, and adjusts systemd and host security settings. It also removes the default nftables configuration and dmesg restriction file.

Despite its name, this feature does not currently install K3s.
K3s and the configuration / setup mode depends on how this node is used.
Additionally including the k3s binary would add ~80MiB and would require the user to use the version provided here and not what ever version they have installed or the autoupdater has upgraded to.

Recommended usage:
* installation
```bash
wget https://extensions.flatcar.org/extensions/k3s-v1.37.2+k3s1-x86-64.raw -O /var/lib/extensions/k3s.raw
systemd-sysext refresh # or reboot
```
* Configure K3s as described below.
* Run `systemctl start k3s` or `systemctl start k3s-agent`.

After the initial start of the service the `.path` units will take care of starting the services.
The `.path` units are used because the sysext is mounted after systemd has created the target wants lists, so `systemctl enable k3s{,-agent}` does not work.

### Configuration

As `/etc` is wiped by default on updates, all configuration has been moved to `/opt`.
* `K3S_TOKEN` is placed in `/opt/rancher/system/k3s{,-agent}.service.env`.
* Configuration is done via the K3s [config.yaml](https://docs.k3s.io/installation/configuration#configuration-file) mechanism in `/opt/rancher/k3s/config.yaml.d/*.yaml`.
  * Defaults from `/opt/rancher/k3s/config.yaml` can also be overwritten there.

## Files

Files present in this feature and their purpose.
See the [feature file reference](/reference/features/) for the semantics of each file type.

| File | Purpose |
|---|---|
| [`exec.config`](https://github.com/gardenlinux/gardenlinux/blob/main/features/k3s/exec.config) ([ref](/reference/features/#exec-config-exec-early-exec-late-exec-post)) | Removes set-user-ID bits from the NFS and CIFS mount helpers, removes GCE reverse-path-filter settings when present, applies the APT service presets, and creates `/etc/rancher`. |
| [`file.exclude`](https://github.com/gardenlinux/gardenlinux/blob/main/features/k3s/file.exclude) ([ref](/reference/features/#file-exclude)) | Removes the dmesg restriction sysctl and the default nftables configuration. |
| [`file.include.markers.yaml`](https://github.com/gardenlinux/gardenlinux/blob/main/features/k3s/file.include.markers.yaml) ([ref](/reference/testing/test-coverage-markers)) | Maps the LSM command-line fragment, IPVS module list, and dmesg sysctl to test-coverage marker IDs. |
| [`file.include/etc/kernel/cmdline.d/90-lsm.cfg`](https://github.com/gardenlinux/gardenlinux/blob/main/features/k3s/file.include/etc/kernel/cmdline.d/90-lsm.cfg) ([`file.include`](/reference/features/#file-include)) | Adds `security=apparmor` to the kernel command line. |
| [`file.include/etc/modules-load.d/ipvs.conf`](https://github.com/gardenlinux/gardenlinux/blob/main/features/k3s/file.include/etc/modules-load.d/ipvs.conf) ([`file.include`](/reference/features/#file-include)) | Loads IPVS scheduler and connection-tracking kernel modules. |
| [`file.include/etc/sysctl.d/40-allow-nonroot-dmesg.conf`](https://github.com/gardenlinux/gardenlinux/blob/main/features/k3s/file.include/etc/sysctl.d/40-allow-nonroot-dmesg.conf) ([`file.include`](/reference/features/#file-include)) | Allows non-root users to read the kernel message buffer. |
| [`file.include/etc/systemd/system-preset/91-disable-apt-daily.preset`](https://github.com/gardenlinux/gardenlinux/blob/main/features/k3s/file.include/etc/systemd/system-preset/91-disable-apt-daily.preset) ([`file.include`](/reference/features/#file-include)) | Disables the APT daily update and upgrade timers and services. |
| [`file.include/etc/systemd/system/etc-rancher.mount`](https://github.com/gardenlinux/gardenlinux/blob/main/features/k3s/file.include/etc/systemd/system/etc-rancher.mount) ([`file.include`](/reference/features/#file-include)) | Bind-mounts persistent `/opt/rancher` configuration at `/etc/rancher`. |
| [`file.include/etc/systemd/system/k3s.path`](https://github.com/gardenlinux/gardenlinux/blob/main/features/k3s/file.include/etc/systemd/system/k3s.path) ([`file.include`](/reference/features/#file-include)) | Starts the server service when the sysext provides `k3s` and a server token exists. |
| [`file.include/etc/systemd/system/k3s-agent.path`](https://github.com/gardenlinux/gardenlinux/blob/main/features/k3s/file.include/etc/systemd/system/k3s-agent.path) ([`file.include`](/reference/features/#file-include)) | Starts the agent service when the sysext provides `k3s` and no server token exists. |
| [`file.include/etc/systemd/system/k3s.service.d/usi.conf`](https://github.com/gardenlinux/gardenlinux/blob/main/features/k3s/file.include/etc/systemd/system/k3s.service.d/usi.conf) ([`file.include`](/reference/features/#file-include)) | Orders the server service after the sysext and Rancher configuration mount. |
| [`file.include/etc/systemd/system/k3s-agent.service.d/usi.conf`](https://github.com/gardenlinux/gardenlinux/blob/main/features/k3s/file.include/etc/systemd/system/k3s-agent.service.d/usi.conf) ([`file.include`](/reference/features/#file-include)) | Orders the agent service after the sysext and Rancher configuration mount, and prevents it from starting on server nodes. |
| [`file.include/etc/systemd/system/multi-user.target.wants/etc-rancher.mount`](https://github.com/gardenlinux/gardenlinux/blob/main/features/k3s/file.include/etc/systemd/system/multi-user.target.wants/etc-rancher.mount) ([`file.include`](/reference/features/#file-include)) | Enables `etc-rancher.mount` for `multi-user.target`. |
| [`file.include/etc/systemd/system/multi-user.target.wants/k3s.path`](https://github.com/gardenlinux/gardenlinux/blob/main/features/k3s/file.include/etc/systemd/system/multi-user.target.wants/k3s.path) ([`file.include`](/reference/features/#file-include)) | Enables `k3s.path` for `multi-user.target`. |
| [`file.include/etc/systemd/system/multi-user.target.wants/k3s-agent.path`](https://github.com/gardenlinux/gardenlinux/blob/main/features/k3s/file.include/etc/systemd/system/multi-user.target.wants/k3s-agent.path) ([`file.include`](/reference/features/#file-include)) | Enables `k3s-agent.path` for `multi-user.target`. |
| [`file.include/opt/rancher/k3s/config.yaml`](https://github.com/gardenlinux/gardenlinux/blob/main/features/k3s/file.include/opt/rancher/k3s/config.yaml) ([`file.include`](/reference/features/#file-include)) | Provides persistent default K3s configuration, including SELinux and secrets encryption. |
| [`file.include/opt/rancher/k3s/config.yaml.d/embedded-registry.yaml`](https://github.com/gardenlinux/gardenlinux/blob/main/features/k3s/file.include/opt/rancher/k3s/config.yaml.d/embedded-registry.yaml) ([`file.include`](/reference/features/#file-include)) | Enables K3s embedded registry support. |
| [`file.include/opt/rancher/k3s/registries.yaml`](https://github.com/gardenlinux/gardenlinux/blob/main/features/k3s/file.include/opt/rancher/k3s/registries.yaml) ([`file.include`](/reference/features/#file-include)) | Provides a persistent registry mirror configuration template. |
| [`file.include/opt/rancher/system/k3s.service.env`](https://github.com/gardenlinux/gardenlinux/blob/main/features/k3s/file.include/opt/rancher/system/k3s.service.env) ([`file.include`](/reference/features/#file-include)) | Provides persistent environment variables, such as `K3S_TOKEN`, for the server service. |
| [`file.include/opt/rancher/system/k3s-agent.service.env`](https://github.com/gardenlinux/gardenlinux/blob/main/features/k3s/file.include/opt/rancher/system/k3s-agent.service.env) ([`file.include`](/reference/features/#file-include)) | Provides persistent environment variables, such as `K3S_TOKEN`, for the agent service. |
| [`file.include/usr/local/lib/systemd/system/k3s.service.env`](https://github.com/gardenlinux/gardenlinux/blob/main/features/k3s/file.include/usr/local/lib/systemd/system/k3s.service.env) ([`file.include`](/reference/features/#file-include)) | Links the server service environment file to its persistent `/opt/rancher` location. |
| [`file.include/usr/local/lib/systemd/system/k3s-agent.service.env`](https://github.com/gardenlinux/gardenlinux/blob/main/features/k3s/file.include/usr/local/lib/systemd/system/k3s-agent.service.env) ([`file.include`](/reference/features/#file-include)) | Links the agent service environment file to its persistent `/opt/rancher` location. |
| [`info.yaml`](https://github.com/gardenlinux/gardenlinux/blob/main/features/k3s/info.yaml) ([ref](/reference/features/#info-yaml-file-structure)) | Declares this as an element and includes `iscsi` and `_selinux`. |
| [`pkg.include`](https://github.com/gardenlinux/gardenlinux/blob/main/features/k3s/pkg.include) ([ref](/reference/features/#pkg-include)) | Installs K3s prerequisites and operational utilities. The `containerd` package is intentionally omitted because K3s supplies it. |

## Related features

**Includes:**

- [`iscsi`](/reference/features/iscsi) — iSCSI support; this feature also includes `multipath` through `iscsi`.
- [`_selinux`](/reference/features/_selinux) — SELinux support, as declared in `info.yaml`.

## Related topics

<RelatedTopics />

