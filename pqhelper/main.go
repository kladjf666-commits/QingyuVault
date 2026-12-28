// Local pipe adapter for age. No file access, plugins, or secrets in argv.
package main

import (
	"bufio"
	"bytes"
	"encoding/json"
	"errors"
	"io"
	"os"
	"strings"

	"filippo.io/age"
)

const maxVault = 64 << 20

var invalid = errors.New("invalid request")

// One JSON line followed by the binary KDBX or age file.
type request struct {
	Op         string
	Passphrase string
	Identity   []byte
	Recipient  string
}

func encrypt(out io.Writer, in io.Reader, recipient age.Recipient) error {
	w, err := age.Encrypt(out, recipient)
	if err != nil {
		return err
	}
	if _, err := io.Copy(w, in); err != nil {
		return err
	}
	return w.Close()
}

func generate(out io.Writer, password string) error {
	id, err := age.GenerateHybridIdentity()
	if err != nil {
		return err
	}
	protector, err := age.NewScryptRecipient(password)
	if err != nil {
		return err
	}
	protector.SetWorkFactor(18)
	if _, err := io.WriteString(out, id.Recipient().String()+"\n"); err != nil {
		return err
	}
	return encrypt(out, strings.NewReader(id.String()+"\n"), protector)
}

func restore(out io.Writer, in io.Reader, req request) error {
	protector, err := age.NewScryptIdentity(req.Passphrase)
	if err != nil {
		return err
	}
	protector.SetMaxWorkFactor(18)
	key, err := age.Decrypt(bytes.NewReader(req.Identity), protector)
	if err != nil {
		return err
	}
	secret, err := io.ReadAll(key)
	if err != nil {
		return err
	}
	id, err := age.ParseHybridIdentity(strings.TrimSpace(string(secret)))
	if err != nil {
		return err
	}
	data, err := age.Decrypt(in, id)
	if err != nil {
		return err
	}
	// Authenticate the entire stream before returning any bytes.
	vault, err := io.ReadAll(io.LimitReader(data, maxVault+1))
	if err != nil || len(vault) > maxVault {
		return invalid
	}
	_, err = out.Write(vault)
	return err
}

func run(input io.Reader, output io.Writer) error {
	in := bufio.NewReaderSize(input, 16384)
	header, err := in.ReadSlice('\n')
	var req request
	if err != nil || json.Unmarshal(header, &req) != nil {
		return invalid
	}
	switch req.Op {
	case "generate":
		return generate(output, req.Passphrase)
	case "seal":
		pub, err := age.ParseHybridRecipient(req.Recipient)
		if err != nil {
			return err
		}
		payload := &io.LimitedReader{R: in, N: maxVault + 1}
		if err := encrypt(output, payload, pub); err != nil {
			return err
		}
		if payload.N == 0 {
			return invalid
		}
		return nil
	case "restore":
		return restore(output, in, req)
	}
	return invalid
}

func main() {
	if len(os.Args) == 2 && os.Args[1] == "--sync" {
		request, err := io.ReadAll(io.LimitReader(os.Stdin, maxRequest+1))
		if err != nil {
			os.Exit(1)
		}
		result, err := syncPacket(request)
		if err != nil {
			os.Exit(1)
		}
		if _, err = os.Stdout.Write(result); err != nil {
			os.Exit(1)
		}
		return
	}
	if err := run(os.Stdin, os.Stdout); err != nil {
		os.Exit(1)
	}
}
