package io.github.qingyu

import android.content.Context
import android.content.Intent
import android.net.Uri
import android.util.AtomicFile
import java.io.ByteArrayOutputStream
import java.io.File

class Changed : Exception()
class SaveFailed : Exception()

class Documents(context: Context) {
    private val resolver = context.contentResolver
    private val recent = context.getSharedPreferences("recent-vault", Context.MODE_PRIVATE)
    private val access = Intent.FLAG_GRANT_READ_URI_PERMISSION or Intent.FLAG_GRANT_WRITE_URI_PERMISSION
    private val previous = AtomicFile(File(context.noBackupFilesDir, "previous.kdbx"))
    fun hasBackup() = previous.baseFile.exists()

    fun lastVault(): Uri? {
        val last = recent.getString("uri", null) ?: return null
        return runCatching {
            resolver.persistedUriPermissions.firstOrNull { it.isReadPermission && it.uri.toString()==last }?.uri
        }.getOrNull()
    }

    // Persist only a user-selected document, and only after successful authentication.
    fun remember(uri: Uri, flags: Int) {
        val old = lastVault()
        if (old == uri) return
        if (flags and Intent.FLAG_GRANT_PERSISTABLE_URI_PERMISSION == 0 ||
            flags and Intent.FLAG_GRANT_READ_URI_PERMISSION == 0) return
        runCatching {
            resolver.takePersistableUriPermission(uri, flags and access)
            recent.edit().putString("uri", uri.toString()).apply()
            if (old != null) resolver.releasePersistableUriPermission(old, access)
        }
    }

    fun forgetVault() {
        val old = lastVault()
        recent.edit().remove("uri").apply()
        if (old != null) runCatching { resolver.releasePersistableUriPermission(old, access) }
    }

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
