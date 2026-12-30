// 仅在临时 Linux 客机运行，核对进程和套接字归属，只输出预定义的台架状态
package main

import (
	"bytes"
	"fmt"
	"net"
	"os"
	"path/filepath"
	"strconv"
	"strings"
	"time"
)

var services = map[string]string{
	"/usr/bin/broker":                        "sys-broker",
	"/usr/bin/mcp_displaymanager":            "display",
	"/usr/bin/mcp_inputmanager":              "input",
	"/usr/bin/mcp_touchserver":               "touch-source",
	"/usr/bin/mcp_input_hmi_test":            "hmi-test",
	"/usr/bin/mcp_viwibridge":                "mcp",
	"/usr/bin/viwi_registry":                 "viwi",
	"/usr/bin/asterix":                       "video",
	"/usr/bin/comm_forwarder_rstp_host":      "host",
	"/vendor/bin/broker":                     "aed-broker",
	"/vendor/bin/comm_forwarder_rstp_remote": "remote",
	"/vendor/bin/hw/vendor.elektrobit.hardware.remotetouch@1.0-service-aed": "hal",
}

// 不把私有日志和触摸坐标发到主机，启动与挂起分别记录
func androidEvents() error {
	name := "/dev/socket/logdw"
	c, err := net.ListenUnixgram("unixgram", &net.UnixAddr{Name: name, Net: "unixgram"})
	if err != nil {
		return err
	}
	defer c.Close()
	if err := os.Chown(name, 1000, 1000); err != nil {
		return err
	}
	if err := os.Chmod(name, 0600); err != nil {
		return err
	}
	if err := c.SetReadDeadline(time.Now().Add(45 * time.Second)); err != nil {
		return err
	}
	b := make([]byte, 4096)
	fmt.Println("LAB log-ready")
	for i := 0; i < 4096; i++ {
		n, _, err := c.ReadFromUnix(b)
		if err != nil {
			return err
		}
		if n < 14 || b[0] != 0 {
			continue
		}
		fields := bytes.SplitN(b[12:n], []byte{0}, 3)
		if len(fields) < 2 {
			continue
		}
		tag, msg := string(fields[0]), string(fields[1])
		switch {
		case tag == "FrameworkInitializer" && msg == "Rudi Runtime initialized!":
			fmt.Println("LAB hal-rudi")
		case tag == "TouchController" && strings.Contains(msg, "Device is not initialized, suspending"):
			fmt.Println("LAB hal-suspended")
		case tag == "TouchController" && strings.Contains(msg, "Failed to create or open touch device"):
			fmt.Println("LAB hal-device-error")
		}
	}
	return fmt.Errorf("Android 日志超过采样上限")
}

// 以 /proc 中的实际可执行文件判断归属，不依赖可修改的命令行参数
func socketOwners() map[string]string {
	owners := make(map[string]string)
	processes, _ := filepath.Glob("/proc/[0-9]*")
	for _, path := range processes {
		target, err := os.Readlink(path + "/exe")
		if err != nil {
			continue
		}
		service, ok := services[strings.TrimPrefix(target, "/sysroot")]
		if !ok {
			continue
		}
		fmt.Println("LAB process", service)
		descriptors, _ := filepath.Glob(path + "/fd/*")
		for _, fd := range descriptors {
			ref, err := os.Readlink(fd)
			if err != nil {
				continue
			}
			if strings.HasPrefix(ref, "socket:[") {
				owners[ref[8:len(ref)-1]] = service
			}
		}
	}
	return owners
}

func connections() error {
	owners := socketOwners()
	raw, err := os.ReadFile("/proc/net/tcp")
	if err != nil {
		return err
	}
	active := make(map[string]string)
	for _, line := range strings.Split(string(raw), "\n") {
		parts := strings.Fields(line)
		if len(parts) < 10 {
			continue
		}
		service, found := owners[parts[9]]
		if !found {
			continue
		}
		if parts[3] == "01" {
			active[parts[1]+" "+parts[2]] = service
		}
		if parts[3] == "0A" && service == "video" && strings.HasSuffix(parts[1], ":11DD") {
			fmt.Println("LAB video-listen")
		}
	}
	for endpoints, client := range active {
		local, remote, _ := strings.Cut(endpoints, " ")
		server := active[remote+" "+local]
		if server == "" {
			continue
		}
		_, hexPort, _ := strings.Cut(remote, ":")
		port, err := strconv.ParseUint(hexPort, 16, 16)
		if err != nil {
			return err
		}
		if port == 14752 || port == 21000 || port == 21100 {
			fmt.Println("LAB tcp", client, server, port)
		}
	}
	return nil
}

func main() {
	var err error
	if len(os.Args) == 2 && os.Args[1] == "log" {
		err = androidEvents()
	} else {
		err = connections()
	}
	if err != nil {
		fmt.Fprintln(os.Stderr, "LAB observer-error")
		os.Exit(1)
	}
}
