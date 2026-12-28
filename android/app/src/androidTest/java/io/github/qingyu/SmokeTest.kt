package io.github.qingyu

import android.app.Activity
import android.app.Instrumentation
import android.content.ContentValues
import android.content.Intent
import android.os.Bundle
import android.provider.MediaStore
import android.view.View
import android.view.ViewGroup
import android.widget.EditText
import android.widget.TextView

/** Run on a clean API 35 emulator. All data is synthetic. */
class SmokeTest : Instrumentation() {
    override fun onCreate(arguments: Bundle?) { super.onCreate(arguments); start() }

    override fun onStart() {
        val report = Bundle()
        try {
            exercise()
            report.putString("smoke","QINGYU_PASS")
            finish(Activity.RESULT_OK,report)
        } catch (error: Throwable) {
            report.putString("smoke",error.stackTraceToString())
            finish(Activity.RESULT_CANCELED,report)
        }
    }

    private fun exercise() {
        val activity=startActivitySync(Intent(targetContext, MainActivity::class.java)
            .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)) as MainActivity
        val resolver=targetContext.contentResolver
        val uri=checkNotNull(resolver.insert(MediaStore.Downloads.EXTERNAL_CONTENT_URI,ContentValues().apply {
            put(MediaStore.MediaColumns.DISPLAY_NAME,"Qingyu-test-"+System.nanoTime()+".kdbx")
            put(MediaStore.MediaColumns.MIME_TYPE,"application/octet-stream")
        }))
        fun find(v:View, s:String):TextView? {
            if (v is TextView && (v.text.toString()==s || v.hint?.toString()==s)) return v
            if (v is ViewGroup) for (i in 0 until v.childCount) find(v.getChildAt(i),s)?.let { return it }
            return null
        }
        fun ui(s:String, action:(TextView)->Unit={}) {
            val until=System.nanoTime()+90_000_000_000L
            while (System.nanoTime()<until) {
                var found=false
                runOnMainSync { find(activity.window.decorView,s)?.let { action(it); found=true } }
                if (found) return
                Thread.sleep(300)
            }
            error("Missing control $s")
        }
        fun click(s:String) = ui(s) { it.performClick() }
        fun fill(s:String,value:String) = ui(s) { (it as EditText).setText(value) }
        try {
            ui("打开密码库")
            // Mirror ACTION_CREATE_DOCUMENT, which returns an existing empty document.
            checkNotNull(resolver.openOutputStream(uri,"wt")).use { it.flush() }
            val documents=Documents(targetContext)
            check(documents.read(uri).isEmpty())
            val probe=VaultModel.create("synthetic-test-01").seal()
            val id="q"+"a".repeat(32)+".pqc"
            val seed=SyncCrypto.secret("synthetic-test-01")
            val packet=SyncCrypto.apply(true,seed,id,probe)
            check(!probe.contentEquals(packet))
            check(SyncCrypto.apply(false,seed,id,packet).contentEquals(probe))
            documents.write(uri,ByteArray(0),probe)
            checkNotNull(resolver.openOutputStream(uri,"wt")).use { it.flush() }
            check(documents.read(uri).isEmpty())
            runOnMainSync { activity.onActivityResult(11,Activity.RESULT_OK,Intent().setData(uri)) }
            fill("主密码，至少 10 个字符","synthetic-test-01")
            fill("再次输入主密码","synthetic-test-01")
            click("加密并创建")
            click("新建密码")
            fill("名称","Smoke example")
            fill("账号","example")
            fill("密码","demo-only")
            click("保存")
            ui("Smoke example")
            click("同步")
            ui("立即同步")
            click("返回")
            click("复制密码")
            click("锁定")
            fill("输入主密码","synthetic-test-01")
            ui("输入主密码") { (it as EditText).onEditorAction(android.view.inputmethod.EditorInfo.IME_ACTION_GO) }
            ui("Smoke example")
            val model=VaultModel.open(documents.read(uri),"synthetic-test-01")
            val settings=CloudSettings(targetContext,uri,model)
            val account=CloudAccount("test","synthetic-token","main",true)
            settings.remember(account,"sample")
            check(settings.account()?.password=="synthetic-token")
            settings.forget()
            check(settings.account()==null)
            click("锁定")
        } finally {
            resolver.delete(uri,null,null)
            runOnMainSync { activity.finish() }
        }
    }
}
