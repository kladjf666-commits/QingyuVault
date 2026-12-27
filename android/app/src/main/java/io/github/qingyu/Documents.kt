package io.github.qingyu

import android.content.Context
import android.net.Uri
import android.util.AtomicFile
import java.io.ByteArrayOutputStream
import java.io.File

class Changed : Exception()
class SaveFailed : Exception()

class Documents(context: Context) {
    private val resolver = context.contentResolver
    private val previous = AtomicFile(File(context.noBackupFilesDir, "previous.kdbx"))
    fun hasBackup() = previous.baseFile.exists()

    fun read(uri: Uri): ByteArray {
        require(uri.scheme == "content")
        return requireNotNull(resolver.openInputStream(uri)).use { stream ->
            val out = ByteArrayOutputStream()
            val buf = ByteArray(32768)
            while (true) {
                val n = stream.read(buf)
                if (n < 0) break
                require(n > 0 && out.size() + n <= LIMIT)
                out.write(buf,0,n)
            }
            out.toByteArray()
        }
    }

    fun export(uri: Uri) = write(uri,ByteArray(0),previous.readFully())

    // Providers may implement writes non-atomically. Keep one local encrypted recovery copy.
    fun write(uri: Uri, expected: ByteArray, bytes: ByteArray) {
        if (!read(uri).contentEquals(expected)) throw Changed()
        if (expected.isNotEmpty()) {
            val stream = previous.startWrite()
            try {
                stream.write(expected)
                previous.finishWrite(stream)
            } catch (e: Exception) {
                previous.failWrite(stream)
                throw e
            }
            check(previous.readFully().contentEquals(expected))
            if (!read(uri).contentEquals(expected)) throw Changed()
        }
        try {
            requireNotNull(resolver.openOutputStream(uri,"wt")).use { it.write(bytes) }
            check(read(uri).contentEquals(bytes))
        } catch (_: Exception) {
            throw SaveFailed()
        }
    }
}
