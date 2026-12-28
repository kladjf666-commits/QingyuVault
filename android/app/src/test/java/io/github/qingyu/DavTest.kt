package io.github.qingyu

import okhttp3.OkHttpClient
import org.junit.Test
import org.junit.Assert.*
import java.io.File
import java.security.KeyStore
import java.security.cert.CertificateFactory
import javax.net.ssl.SSLContext
import javax.net.ssl.TrustManagerFactory
import javax.net.ssl.X509TrustManager

class DavTest {
    private val account=CloudAccount("unit","mock","main",false)

    @Test fun rejectUnverifiedData() {
        assertThrows(IllegalArgumentException::class.java) {
            Nutstore(account,"http://127.0.0.1/",OkHttpClient.Builder())
        }
        val local=VaultModel.create("synthetic-password")
        val bytes=local.seal()
        val snapshot=EncryptedSnapshot(local,bytes)
        val altered=bytes.copyOf().also { it[it.size-60]=(it[it.size-60].toInt() xor 1).toByte() }
        val extra=bytes+"not-encrypted".toByteArray()
        for (data in listOf("plain".toByteArray(),altered,extra,bytes.copyOf(32))) {
            assertThrows(SyncError::class.java) { EncryptedSnapshot(local,data) }
        }
        assertTrue(runCatching { EncryptedSnapshot(local.reopen(extra),extra) }.isFailure)
        bytes.fill(0)
        assertFalse(snapshot.copyBytes().contentEquals(bytes))
    }

    @Test fun withLocalWebDavServer() {
        val url=System.getenv("QINGYU_MOCK_DAV") ?: return
        require(url.startsWith("https://127.0.0.1:"))
        val cert=File(System.getenv("QINGYU_MOCK_CERT")).inputStream().use {
            CertificateFactory.getInstance("X.509").generateCertificate(it)
        }
        val store=KeyStore.getInstance(KeyStore.getDefaultType()).apply {
            load(null,null)
            setCertificateEntry("loopback",cert)
        }
        val tm=TrustManagerFactory.getInstance(TrustManagerFactory.getDefaultAlgorithm())
        tm.init(store)
        val trust=tm.trustManagers.single() as X509TrustManager
        val tls=SSLContext.getInstance("TLS")
        tls.init(null,arrayOf(trust),null)
        fun connect(a:CloudAccount)=Nutstore(a,url,OkHttpClient.Builder().sslSocketFactory(tls.socketFactory,trust)) { request ->
            val process=ProcessBuilder(System.getProperty("qingyu.helper"),"--sync").start()
            process.outputStream.use { it.write(request) }
            val result=process.inputStream.use { it.readBytes() }
            if (process.waitFor()==0) result else null
        }
        val client=connect(account)
        val password="sample-password-青屿"
        assertThrows(SyncError::class.java) { client.exchange(master="wrong") }
        val first=client.exchange(master=password)
        val bytes=first.bytes!!
        assertArrayEquals(bytes,connect(CloudAccount("unit","mock","legacy",false)).exchange(master=password).bytes)
        val model=VaultModel.open(bytes,"sample-password-青屿")
        val e=model.records.single()
        val edited=model.save(e,e.group,e.title,"from Android",e.secret,e.notes,"",false,false)
        val update=edited.seal()
        assertEquals("push",client.exchange(EncryptedSnapshot(edited,update),first.name).action)
        assertEquals("conflict",client.exchange(EncryptedSnapshot(model,model.seal()),first.name).action)
        assertArrayEquals(update,client.exchange(master=password).bytes)
    }
}
