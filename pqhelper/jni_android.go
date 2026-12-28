package main

/*
#include <jni.h>
static int sizeOf(JNIEnv *env, jbyteArray data) {
    return (*env)->GetArrayLength(env, data);
}
static void readBytes(JNIEnv *env, jbyteArray data, void *dst, int n) {
    (*env)->GetByteArrayRegion(env, data, 0, n, dst);
}
static jbyteArray output(JNIEnv *env, void *src, int n) {
    jbyteArray data = (*env)->NewByteArray(env, n);
    if (data) (*env)->SetByteArrayRegion(env, data, 0, n, src);
    return data;
}
*/
import "C"
import (
	"runtime"
	"unsafe"
)

//export Java_io_github_qingyu_SyncCrypto_transform
func Java_io_github_qingyu_SyncCrypto_transform(env *C.JNIEnv, self C.jobject, data C.jbyteArray) C.jbyteArray {
	runtime.LockOSThread()
	defer runtime.UnlockOSThread()
	if data == 0 {
		return 0
	}
	n := C.sizeOf(env, data)
	if n < 34 || n > maxRequest {
		return 0
	}
	buf := make([]byte, int(n))
	C.readBytes(env, data, unsafe.Pointer(&buf[0]), n)
	result, err := syncPacket(buf)
	if err != nil {
		return 0
	}
	return C.output(env, unsafe.Pointer(&result[0]), C.int(len(result)))
}
