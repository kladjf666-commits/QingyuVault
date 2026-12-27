package io.github.qingyu

import org.junit.Test
import org.junit.Assert.*

class DavTest {
    @Test fun withLocalWebDavServer() {
        val url=System.getenv("QINGYU_MOCK_DAV") ?: return
        require(url.startsWith("http://127.0.0.1:"))
        val client=Nutstore(CloudAccount("unit","mock","main",false),url)
        val first=client.exchange()
        val bytes=first.bytes!!
        val model=VaultModel.open(bytes,"sample-password-青屿")
        val e=model.records.single()
        val update=model.save(e,e.group,e.title,"from Android",e.secret,"","",false,false).seal()
        assertEquals("push",client.exchange(update,first.name).action)
        assertEquals("conflict",client.exchange(model.seal(),first.name).action)
        assertArrayEquals(update,client.exchange().bytes)
    }
}
