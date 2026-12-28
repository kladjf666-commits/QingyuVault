package io.github.qingyu

import java.security.MessageDigest

internal object SyncCrypto {
    private external fun transform(request:ByteArray):ByteArray?
    private val library by lazy { System.loadLibrary("qingyupq") }
    private val prefix="QYPQ0001".toByteArray()

    fun secret(password:String):ByteArray {
        if (password.isEmpty()) throw SyncError("请填写密码库主密码")
        val md=MessageDigest.getInstance("SHA-256")
        md.update("QingyuVault/PQ1/session\u0000".toByteArray())
        return md.digest(password.toByteArray())
    }

    fun native(request:ByteArray):ByteArray? {
        library
        return transform(request)
    }

    fun apply(seal:Boolean, secret:ByteArray, name:String, data:ByteArray,
              adapter:(ByteArray)->ByteArray? = ::native):ByteArray {
        val header=byteArrayOf((if (seal) 69 else 68).toByte())+secret+(name+"\n").toByteArray()
        val request=header+data
        header.fill(0)
        try {
            val result=adapter(request)
            if (result==null || result.isEmpty() || (seal && !result.take(8).toByteArray().contentEquals(prefix)))
                throw SyncError("后量子验证失败，请核对主密码与云端文件完整性")
            return result
        } catch (_:LinkageError) {
            throw SyncError("后量子组件不可用，已暂停同步")
        } finally {
            request.fill(0)
        }
    }
}
