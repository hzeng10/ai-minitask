// AI MiniTask · Go runner — subprocess execution + hard timeout.
package main

import (
	"bytes"
	"context"
	"fmt"
	"io"
	"os/exec"
	"strings"
	"sync"
	"time"
)

// subResult is the outcome of one subprocess invocation (one case).
type subResult struct {
	cmd            []string
	cwd            string
	exitCode       int
	timedOut       bool
	stdoutTail     string
	stderrTail     string
	elapsedSeconds float64
	spawnFailed    bool
	spawnError     string
}

// runSubprocess executes `cmd` with stdout/stderr captured asynchronously,
// then enforces a hard timeout via context.WithTimeout. On timeout, the
// process is killed (SIGKILL on POSIX, TerminateProcess on Windows).
func runSubprocess(cmd []string, cwd string, env map[string]string,
	timeout time.Duration) subResult {

	ctx, cancel := context.WithTimeout(context.Background(), timeout)
	defer cancel()

	c := exec.CommandContext(ctx, cmd[0], cmd[1:]...)
	c.Dir = cwd
	if len(env) > 0 {
		envSlice := append([]string{}, c.Environ()...)
		for k, v := range env {
			envSlice = append(envSlice, k+"="+v)
		}
		c.Env = envSlice
	}
	stdoutPipe, err := c.StdoutPipe()
	if err != nil {
		return subResult{
			cmd: cmd, cwd: cwd, exitCode: -1, timedOut: false,
			stderrTail:  fmt.Sprintf("StdoutPipe failed: %v", err),
			spawnFailed: true, spawnError: err.Error(),
		}
	}
	stderrPipe, err := c.StderrPipe()
	if err != nil {
		return subResult{
			cmd: cmd, cwd: cwd, exitCode: -1, timedOut: false,
			stderrTail:  fmt.Sprintf("StderrPipe failed: %v", err),
			spawnFailed: true, spawnError: err.Error(),
		}
	}

	start := time.Now()
	if err := c.Start(); err != nil {
		return subResult{
			cmd: cmd, cwd: cwd, exitCode: -1, timedOut: false,
			stderrTail:  fmt.Sprintf("spawn failed: %v", err),
			spawnFailed: true, spawnError: err.Error(),
		}
	}

	var stdoutBuf, stderrBuf bytes.Buffer
	var wg sync.WaitGroup
	wg.Add(2)
	go func() { defer wg.Done(); io.Copy(&stdoutBuf, stdoutPipe) }()
	go func() { defer wg.Done(); io.Copy(&stderrBuf, stderrPipe) }()

	err = c.Wait()
	elapsed := time.Since(start).Seconds()
	wg.Wait()

	exitCode := 0
	timedOut := false
	if err != nil {
		if ctx.Err() == context.DeadlineExceeded {
			timedOut = true
			exitCode = -1
		} else if exitErr, ok := err.(*exec.ExitError); ok {
			exitCode = exitErr.ExitCode()
		} else {
			exitCode = -1
		}
	}

	return subResult{
		cmd: cmd, cwd: cwd,
		exitCode: exitCode, timedOut: timedOut,
		stdoutTail:     tailBytes(stdoutBuf.Bytes(), 4096),
		stderrTail:     tailBytes(stderrBuf.Bytes(), 4096),
		elapsedSeconds: round4(elapsed),
	}
}

func tailBytes(b []byte, n int) string {
	if len(b) > n {
		b = b[len(b)-n:]
	}
	return strings.ToValidUTF8(string(b), "?")
}

func round4(n float64) float64 {
	return float64(int64(n*10000+0.5)) / 10000.0
}

func round1(n float64) float64 {
	return float64(int64(n*10+0.5)) / 10.0
}
