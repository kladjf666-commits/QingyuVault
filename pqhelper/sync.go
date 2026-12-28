package main

import (
	"bytes"
	"crypto/aes"
	"crypto/cipher"
	"crypto/rand"
	"crypto/sha256"
	"io"
	"regexp"

	"filippo.io/age"
	"golang.org/x/crypto/argon2"
)

// Each immutable snapshot is self-contained. V1 fixes all algorithms and sizes.
// magic | salt | GCM nonce | wrapped native age identity | binary age file.
const magic = "QYPQ0001"
const saltEnd = len(magic) + 16
const nonceEnd = saltEnd + 12
const payloadAt = nonceEnd + 77 + 16
const maxDB = 16 << 20
const maxPacket = maxDB + 65536
const maxRequest = maxPacket + 512

var syncName = regexp.MustCompile(`^q[0-9a-f]{32}(-[0-9a-f]{32}){0,5}\.pqc$`)

func validDB(b []byte) bool {
	return len(b) >= 12 && len(b) <= maxDB &&
		bytes.Equal(b[:8], []byte{3, 217, 162, 154, 103, 251, 75, 181}) && b[10] == 4 && b[11] == 0
}

func protector(seed, header, name, payload []byte) (cipher.AEAD, []byte, error) {
	// Bind the version, ancestry and complete age ciphertext to the wrapped key.
	hash := sha256.Sum256(payload)
	aad := append(bytes.Clone(header), name...)
	aad = append(aad, hash[:]...)
	key := argon2.IDKey(seed, header[len(magic):saltEnd], 4, 64*1024, 2, 32)
	defer clear(key)
	block, err := aes.NewCipher(key)
	if err != nil {
		return nil, nil, err
	}
	aead, err := cipher.NewGCM(block)
	return aead, aad, err
}

func sealSync(seed, name, db []byte) ([]byte, error) {
	if !validDB(db) {
		return nil, invalid
	}
	id, err := age.GenerateHybridIdentity()
	if err != nil {
		return nil, err
	}
	var file bytes.Buffer
	if err = encrypt(&file, bytes.NewReader(db), id.Recipient()); err != nil {
		return nil, err
	}
	payload := file.Bytes()
	header := make([]byte, nonceEnd, payloadAt+len(payload))
	copy(header, magic)
	if _, err = rand.Read(header[len(magic):]); err != nil {
		return nil, err
	}
	aead, aad, err := protector(seed, header, name, payload)
	if err != nil {
		return nil, err
	}
	secret := []byte(id.String())
	defer clear(secret)
	wrapped := aead.Seal(nil, header[saltEnd:], secret, aad)
	if len(header)+len(wrapped) != payloadAt || payloadAt+len(payload) > maxPacket {
		return nil, invalid
	}
	return append(append(header, wrapped...), payload...), nil
}

func openSync(seed, name, packet []byte) ([]byte, error) {
	if len(packet) <= payloadAt || len(packet) > maxPacket || !bytes.HasPrefix(packet, []byte(magic)) {
		return nil, invalid
	}
	payload := packet[payloadAt:]
	if !bytes.HasPrefix(payload, []byte("age-encryption.org/v1\n-> mlkem768x25519 ")) {
		return nil, invalid
	}
	aead, aad, err := protector(seed, packet[:nonceEnd], name, payload)
	if err != nil {
		return nil, err
	}
	secret, err := aead.Open(nil, packet[saltEnd:nonceEnd], packet[nonceEnd:payloadAt], aad)
	if err != nil {
		return nil, err
	}
	defer clear(secret)
	id, err := age.ParseHybridIdentity(string(secret))
	if err != nil {
		return nil, err
	}
	reader, err := age.Decrypt(bytes.NewReader(payload), id)
	if err != nil {
		return nil, err
	}
	db, err := io.ReadAll(io.LimitReader(reader, maxDB+1))
	if err != nil || !validDB(db) {
		return nil, invalid
	}
	return db, nil
}

// Private local interface: operation, 32-byte session secret, name + LF, data.
func syncPacket(request []byte) ([]byte, error) {
	if len(request) < 34 || len(request) > maxRequest {
		return nil, invalid
	}
	seed := request[1:33]
	defer clear(seed)
	name, data, ok := bytes.Cut(request[33:], []byte{'\n'})
	if !ok || !syncName.Match(name) {
		return nil, invalid
	}
	switch request[0] {
	case 'E':
		return sealSync(seed, name, data)
	case 'D':
		return openSync(seed, name, data)
	}
	return nil, invalid
}
