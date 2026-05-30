// AI MiniTask · Go runner — PNG header parsing (no external deps).
package main

import (
	"encoding/binary"
	"fmt"
	"io"
	"os"
)

var pngMagic = []byte{0x89, 'P', 'N', 'G', 0x0d, 0x0a, 0x1a, 0x0a}

// readPNGDimensions reads the first 24 bytes of a PNG file and decodes the
// IHDR width/height. Returns an error if the file is too short, has a bad
// magic, or is not an IHDR-first PNG.
func readPNGDimensions(path string) (uint32, uint32, error) {
	f, err := os.Open(path)
	if err != nil {
		return 0, 0, fmt.Errorf("open: %w", err)
	}
	defer f.Close()
	buf := make([]byte, 24)
	if _, err := io.ReadFull(f, buf); err != nil {
		return 0, 0, fmt.Errorf("short read: %w", err)
	}
	for i, b := range pngMagic {
		if buf[i] != b {
			return 0, 0, fmt.Errorf("bad PNG magic")
		}
	}
	if string(buf[12:16]) != "IHDR" {
		return 0, 0, fmt.Errorf("not IHDR chunk")
	}
	width := binary.BigEndian.Uint32(buf[16:20])
	height := binary.BigEndian.Uint32(buf[20:24])
	return width, height, nil
}
