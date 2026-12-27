package io.github.qingyu

import org.junit.Assert.*
import org.junit.Test
import java.io.File

class InteropTest {
    private val passphrase = "sample-password-青屿"
    @Test fun localRoundtrip() {
        val db = VaultModel.create(passphrase).addGroup("演示")
        val entry = db.save(null,db.groups.last(),"测试","demo","fictional","","",false,true)
        val saved = entry.save(null,db.groups.first(),"笔记","","","line1\nline2","",true,false)
        val bytes = saved.seal()
        val check = VaultModel.open(bytes,passphrase)
        assertEquals(2,check.records.size)
        assertEquals("line1\nline2",check.records.first { it.isNote }.notes)
        val record = check.records.first { it.favorite }
        assertEquals("演示",record.group.name)
        val edited = check.save(record,check.groups.first(),"修改","new","new password","","",false,false)
        assertEquals(2,edited.records.size)
        assertEquals("new",edited.records.first { !it.isNote }.account)
        assertEquals(1, edited.trash(edited.records.first { !it.isNote }).records.size)
        assertTrue(runCatching { VaultModel.open(bytes,"wrong") }.isFailure)
        System.getenv("QINGYU_TEST_DIR")?.let { File(it,"android.kdbx").writeBytes(bytes) }
    }

    @Test fun fromDesktop() {
        val dir = System.getenv("QINGYU_TEST_DIR") ?: return
        val db = VaultModel.open(File(dir,"desktop.kdbx").readBytes(),passphrase)
        val entry = db.records.first { it.favorite }
        assertEquals("demo-1",entry.account)
        assertEquals("演示",entry.group.name)
        assertEquals("demo-secret",entry.secret)
        assertNotNull(entry.item.customIconUuid)
        assertEquals("first\nsecond",db.records.first { it.isNote }.notes)
        val changed = db.save(entry,entry.group,entry.title,"edited-on-android",entry.secret,
                              entry.notes,entry.url,false,true)
        File(dir,"edited.kdbx").writeBytes(changed.seal())
    }
}
