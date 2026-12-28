@file:Suppress("DEPRECATION")
package io.github.qingyu


import android.app.Activity
import android.content.*
import android.graphics.Color
import android.graphics.Typeface
import android.graphics.drawable.GradientDrawable
import android.net.Uri
import android.os.*
import android.text.InputType
import android.text.TextWatcher
import android.text.Editable
import android.text.method.PasswordTransformationMethod
import android.view.*
import android.view.inputmethod.InputMethodManager
import android.view.inputmethod.EditorInfo
import android.widget.*
import java.util.UUID
import java.util.concurrent.Executors

class MainActivity : Activity() {
    private val ink = Color.rgb(21,38,68)
    private val jade = Color.rgb(4,108,94)
    private val mint = Color.rgb(216,244,235)
    private val muted = Color.rgb(79,105,110)
    private val white = Color.WHITE
    private val documents by lazy { Documents(applicationContext) }
    private val logos by lazy { Logos(applicationContext) }
    private val handler = Handler(Looper.getMainLooper())
    private val clipboard by lazy { getSystemService(ClipboardManager::class.java) }
    private var pendingClip: String? = null
    private var expires = 0L
    private var db: VaultModel? = null
    private var location: Uri? = null
    private var pendingGrant: Pair<Uri,Int>? = null
    private var snapshot = ByteArray(0)
    @Volatile private var generation = 0
    private var syncStatus = ""
    private var busy = false
    private var creating = false
    private var query = ""
    private var filter = 0
    private var back: (() -> Unit)? = null
    private val lockTimer = Runnable { lock() }
    private val clearTimer = Runnable { clearExpired() }

    companion object {
        private const val OPEN = 10
        private const val NEW = 11
        private const val RECOVERY = 12
        private const val DOWNLOAD = 13
        private val worker = Executors.newSingleThreadExecutor()
    }

    override fun onCreate(state: Bundle?) {
        super.onCreate(state)
        window.addFlags(WindowManager.LayoutParams.FLAG_SECURE)
        if (Build.VERSION.SDK_INT >= 33) {
            onBackInvokedDispatcher.registerOnBackInvokedCallback(0) { onBackPressed() }
        }
        location = documents.lastVault()
        unlockPage()
    }

    override fun onBackPressed() {
        if (!busy) back?.invoke() ?: finish()
    }

    override fun onUserInteraction() {
        super.onUserInteraction()
        handler.removeCallbacks(lockTimer)
        if (!busy) handler.postDelayed(lockTimer,180000)
    }

    override fun onStop() {
        lock()
        super.onStop()
    }

    override fun onWindowFocusChanged(focus: Boolean) {
        super.onWindowFocusChanged(focus)
        if (focus) clearExpired()
    }

    private fun lock() {
        generation++
        handler.removeCallbacks(lockTimer)
        db = null
        syncStatus = ""
        busy = false
        query = ""
        filter = 0
        snapshot = ByteArray(0)
        if (!isFinishing && !isDestroyed) unlockPage()
    }

    private fun copy(value: String) {
        if (value.isEmpty()) return
        val id = "青屿 " + UUID.randomUUID()
        val clip = ClipData.newPlainText(id,value)
        clip.description.extras = PersistableBundle().apply {
            putBoolean("android.content.extra.IS_SENSITIVE",true)
        }
        clipboard.setPrimaryClip(clip)
        pendingClip = id
        expires = SystemClock.elapsedRealtime() + 30000
        handler.removeCallbacks(clearTimer)
        handler.postDelayed(clearTimer,30000)
        if (Build.VERSION.SDK_INT < 33) toast("已复制")
    }

    private fun clearExpired() {
        val id = pendingClip ?: return
        if (SystemClock.elapsedRealtime() < expires || !hasWindowFocus()) return
        pendingClip = null
        if (clipboard.primaryClipDescription?.label?.toString() == id) {
            if (Build.VERSION.SDK_INT >= 28) clipboard.clearPrimaryClip()
            else clipboard.setPrimaryClip(ClipData.newPlainText("",""))
        }
    }

    private fun dp(n:Int) = (resources.displayMetrics.density*n + .5f).toInt()
    private fun toast(msg:String) = Toast.makeText(this,msg,Toast.LENGTH_SHORT).show()
    private fun box(color:Int, radius:Int=16) = GradientDrawable().apply {
        setColor(color)
        cornerRadius = dp(radius).toFloat()
    }
    private fun column() = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL }
    private fun row() = LinearLayout(this).apply { gravity = Gravity.CENTER_VERTICAL }
    private fun LinearLayout.put(v:View, gap:Int=8, weight:Float=0f, height:Int=-2) {
        val vertical = orientation == LinearLayout.VERTICAL
        val params = LinearLayout.LayoutParams(if (vertical) -1 else if (weight>0) 0 else -2,height,weight)
        if (vertical) params.topMargin = dp(gap) else params.marginStart = dp(gap)
        addView(v,params)
    }
    private fun label(s:String, size:Int=15, color:Int=ink, bold:Boolean=false) = TextView(this).apply {
        text = s
        textSize = size.toFloat()
        setTextColor(color)
        if (bold) setTypeface(null,Typeface.BOLD)
        setLineSpacing(dp(2).toFloat(),1f)
    }
    private fun button(s:String, primary:Boolean=false, click:()->Unit) = Button(this).apply {
        text = s
        isAllCaps = false
        textSize = 14f
        setTextColor(if (primary) white else jade)
        background = android.graphics.drawable.RippleDrawable(
            android.content.res.ColorStateList.valueOf(0x28658885), box(if (primary) jade else mint,15), null)
        minWidth = 0
        minimumWidth = 0
        minimumHeight = dp(48)
        setPadding(dp(12),dp(8),dp(12),dp(8))
        setOnClickListener { click() }
    }
    private fun input(hintText:String, value:String="", secret:Boolean=false, multi:Boolean=false) =
        EditText(this).apply {
            hint = hintText
            textSize = 16f
            setTextColor(ink)
            setHintTextColor(muted)
            setSingleLine(!multi)
            inputType = InputType.TYPE_CLASS_TEXT or
                (if (secret) InputType.TYPE_TEXT_VARIATION_PASSWORD else InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS) or
                (if (multi) InputType.TYPE_TEXT_FLAG_MULTI_LINE else 0)
            imeOptions = android.view.inputmethod.EditorInfo.IME_FLAG_NO_PERSONALIZED_LEARNING
            if (multi) { minLines = 4; gravity = Gravity.TOP }
            background = box(white,14).apply { setStroke(dp(1),0xffd6e7e3.toInt()) }
            setPadding(dp(14),dp(14),dp(14),dp(14))
            isSaveEnabled = false
            setText(value)
        }

    private fun page(scroll:Boolean=true, previous:(()->Unit)?=null): LinearLayout {
        back = previous
        currentFocus?.let { getSystemService(InputMethodManager::class.java).hideSoftInputFromWindow(it.windowToken,0) }
        val body = column().apply { setPadding(dp(20),dp(12),dp(20),dp(20)) }
        val container = if (scroll) ScrollView(this).apply { addView(body) } else body
        val root = FrameLayout(this).apply {
            importantForAutofill = View.IMPORTANT_FOR_AUTOFILL_NO_EXCLUDE_DESCENDANTS
            isSaveFromParentEnabled = false
            addView(container,FrameLayout.LayoutParams(-1,-1))
            if (Build.VERSION.SDK_INT >= 35) setOnApplyWindowInsetsListener { v,i ->
                val b = i.getInsets(WindowInsets.Type.systemBars() or WindowInsets.Type.displayCutout() or WindowInsets.Type.ime())
                v.setPadding(b.left,b.top,b.right,b.bottom)
                i
            }
        }
        setContentView(root)
        return body
    }

    private fun picker(code:Int) {
        val intent = Intent(if (code==OPEN) Intent.ACTION_OPEN_DOCUMENT else Intent.ACTION_CREATE_DOCUMENT)
        intent.addCategory(Intent.CATEGORY_OPENABLE)
        intent.type = if (code==OPEN) "*/*" else "application/octet-stream"
        if (code!=OPEN) intent.putExtra(Intent.EXTRA_TITLE, when(code) {
            NEW -> "青屿.kdbx"
            DOWNLOAD -> "青屿-坚果云.kdbx"
            else -> "青屿-恢复.kdbx"
        })
        try { startActivityForResult(intent,code) }
        catch (_: ActivityNotFoundException) { toast("请启用系统文件管理器") }
    }

    public override fun onActivityResult(requestCode:Int,resultCode:Int,data:Intent?) {
        super.onActivityResult(requestCode,resultCode,data)
        if (resultCode!=RESULT_OK) return
        val uri = data?.data ?: return
        if (uri.scheme!="content") return
        if (requestCode==OPEN || requestCode==NEW || requestCode==DOWNLOAD)
            pendingGrant = uri to data.flags
        if (requestCode==DOWNLOAD) {
            cloudPage(uri)
        } else if (requestCode==RECOVERY) {
            task("正在导出加密备份",{ documents.export(uri) }) { unlockPage(); toast("已导出上一次保存前的库") }
        } else if (requestCode==OPEN || requestCode==NEW) {
            location = uri
            creating = requestCode==NEW
            unlockPage()
        }
    }

    private fun rememberSelection(uri: Uri) {
        val grant = pendingGrant ?: return
        if (grant.first == uri) {
            documents.remember(uri,grant.second)
            pendingGrant = null
        }
    }

    private fun unlockPage() {
        val body = page()
        val uri = location
        body.put(label("青屿密码库",26,ink,true))
        body.put(label("Q I N G Y U     /     本地加密",13,jade,true),3)
        body.put(ImageView(this).apply {
            setImageResource(R.drawable.dial_flat)
            scaleType = ImageView.ScaleType.FIT_CENTER
            background = box(Color.rgb(206,251,233),24)
        },18,height=dp(if (uri==null) 236 else 132))
        if (uri!=null) {
            val name = uri.lastPathSegment?.substringAfterLast('/')?.takeLast(46).orEmpty()
            body.put(label(if (creating) "新建 · $name" else "已锁定 · $name",16,ink,true),18)
            val pass = input(if (creating) "主密码，至少 10 个字符" else "输入主密码",secret=true)
            val confirm = input("再次输入主密码",secret=true)
            body.put(pass)
            if (creating) body.put(confirm)
            val submit = button(if (creating) "加密并创建" else "解锁密码库",true) {
                val key = pass.text.toString()
                if (key.isBlank() || (creating && key.length<10)) toast("请输入有效的主密码")
                else if (creating && key!=confirm.text.toString()) toast("两次输入不一致")
                else {
                    pass.text.clear()
                    confirm.text.clear()
                    val newFile = creating
                    task("正在验证密码库",{
                        if (newFile) {
                            val model = VaultModel.create(key)
                            val bytes = model.seal()
                            documents.write(uri,ByteArray(0),bytes)
                            model to bytes
                        } else {
                            val bytes = documents.read(uri)
                            VaultModel.open(bytes,key) to bytes
                        }
                    }) { (model,bytes) ->
                        rememberSelection(uri)
                        creating=false
                        db=model
                        snapshot=bytes
                        syncStatus=""
                        afterChange()
                    }
                }
            }
            body.put(submit,14)
            if (creating) pass.imeOptions = pass.imeOptions or EditorInfo.IME_ACTION_NEXT
            val last = if (creating) confirm else pass
            last.imeOptions = last.imeOptions or EditorInfo.IME_ACTION_GO
            last.setOnEditorActionListener { _,action,event ->
                if (action==EditorInfo.IME_ACTION_GO || action==EditorInfo.IME_ACTION_DONE ||
                    event?.keyCode==KeyEvent.KEYCODE_ENTER) {
                    if (!busy && (event==null || event.action==KeyEvent.ACTION_DOWN && event.repeatCount==0))
                        submit.performClick()
                    true
                } else false
            }
            pass.requestFocus()
        } else {
            body.put(label("随身携带你的密码库",21,ink,true),24)
            body.put(label("打开电脑上的 .kdbx 文件，或在手机上新建。请妥善保存主密码，遗失后无法找回。",14,muted))
        }
        body.put(button(if (uri==null) "打开密码库" else "选择其他密码库",uri==null) { picker(OPEN) },16)
        body.put(button("新建密码库") { picker(NEW) })
        body.put(button("从坚果云下载") { picker(DOWNLOAD) })
        if (uri!=null && uri==documents.lastVault()) body.put(button("忘记此位置（保留文件）") {
            documents.forgetVault()
            location=null
            pendingGrant=null
            unlockPage()
        })
        if (documents.hasBackup()) body.put(button("导出最近一次加密备份") { picker(RECOVERY) })
    }


    private fun <T> task(message:String,work:()->T,failure:((Throwable)->Unit)?=null,done:(T)->Unit) {
        if (busy) return
        busy=true
        handler.removeCallbacks(lockTimer)
        val id=++generation
        val screen=page()
        screen.put(ProgressBar(this),72)
        screen.put(label(message,16,muted).apply { gravity=Gravity.CENTER })
        worker.execute {
            val result = runCatching { work() }
            handler.post {
                if (id!=generation || isDestroyed || isFinishing) return@post
                busy=false
                result.fold({
                    done(it)
                    onUserInteraction()
                }, { error ->
                    if (failure!=null && error !is Changed && error !is SaveFailed && error !is OutOfMemoryError) {
                        failure(error)
                        onUserInteraction()
                        return@post
                    }
                    val reason = when(error) {
                        is Changed -> "文件已变更，已停止写入。请重新打开最新文件。"
                        is SaveFailed -> "写入未确认，请检查原文件，必要时导出加密备份。"
                        is OutOfMemoryError -> "内存不足，请使用桌面端打开。"
                        else -> if (db==null) "请检查主密码、读写权限和文件格式（KDBX 4，最多 16 MB）。"
                                else "保存失败，请检查文件权限和可用空间。"
                    }
                    lock()
                    toast(reason)
                })
            }
        }
    }

    private fun save(model:VaultModel) {
        val uri = location ?: return
        val before = snapshot
        task("正在加密保存",{
            val bytes=model.seal()
            documents.write(uri,before,bytes)
            bytes
        }) {
            db=model
            snapshot=it
            filter=0
            query=""
            toast("已保存")
            afterChange()
        }
    }

    private fun afterChange() {
        val model=db ?: return
        val account=runCatching { CloudSettings(this,location!!,model).account() }.getOrElse {
            syncStatus="无法读取授权，请重新连接坚果云"
            null
        }
        if (account!=null) synchronize(account,automatic=true) else {
            if (syncStatus.startsWith("坚果云 ·")) syncStatus="已保存在本机，点击同步"
            library()
        }
    }

    private fun cloudPage(destination:Uri?=null) {
        val settings=if (destination==null) CloudSettings(this,location!!,db!!) else null
        val cached=runCatching { settings?.account() }.getOrNull()
        val body=heading("坚果云同步") { if (destination==null) library() else unlockPage() }
        body.put(label("后量子同步    /    ML-KEM-768 + X25519",13,jade,true),20)
        body.put(label("主密码自动解锁同步密钥。请先升级所有设备。手动同步或下载会为旧版快照创建加密副本，保留原件，旧客户端将无法继续同步。",14,muted))
        body.put(label("在坚果云网页的「账户信息 → 安全选项 → 第三方应用管理」创建应用密码。请勿输入坚果云登录密码。",14,muted))
        val user=input("坚果云账号",cached?.user.orEmpty())
        val token=input(if (cached!=null) "留空使用已保存的应用密码" else "坚果云应用密码",secret=true)
        val name=input("同步名",cached?.name ?: "main")
        val master=input("云端密码库的主密码，仅在本机使用",secret=true)
        body.put(user,18)
        body.put(token)
        body.put(label("同步名  ·  所有设备填写相同名称",13,muted),16)
        body.put(name)
        if (destination!=null) body.put(master)
        val auto=CheckBox(this).apply {
            text="在本机加密记住授权，解锁和保存时同步"
            isChecked=cached!=null
        }
        body.put(auto,10)
        body.put(label(if (destination!=null) "下载到刚选定的新文件中。主密码仅用于本地验证。"
            else "首次同步会上传本机加密库。每次上传保留旧版，计入坚果云空间。另一台设备请在锁定页选择「从坚果云下载」。",14,muted))
        body.put(button(if (destination!=null) "下载并解锁" else "立即同步",true) {
            val id=user.text.toString().trim()
            val secret=token.text.toString().ifEmpty { if (id==cached?.user) cached.password else "" }
            val account=try { CloudAccount(id,secret,name.text.toString().trim(),auto.isChecked) }
                catch (e:SyncError) { toast(e.message.orEmpty()); return@button }
            if (destination!=null && master.text.isEmpty()) { toast("请输入密码库主密码"); return@button }
            synchronize(account,destination,master.text.toString())
        },18)
        if (cached!=null) body.put(button("停止自动同步并清除授权") {
            settings?.forget()
            syncStatus=""
            library()
            toast("本机已断开，云端文件保留")
        })
    }

    private fun synchronize(a:CloudAccount,dest:Uri?=null,key:String="",automatic:Boolean=false,
                            force:List<String> = emptyList(), take:List<String> = emptyList()) {
        val original=db
        val before=snapshot
        val uri=dest ?: location ?: return
        val prefs=original?.let { CloudSettings(this,uri,it) }
        val base=prefs?.base(a).orEmpty()
        val id=generation+1
        task("正在同步坚果云…",{
            if (dest==null && !documents.read(uri).contentEquals(before)) throw Changed()
            val upload=if (dest==null) EncryptedSnapshot(requireNotNull(original),before) else null
            val result=Nutstore(a) { id==generation }.exchange(upload,base,force,take,automatic,key)
            var loaded=original
            if (result.bytes!=null) {
                val bytes=result.bytes
                loaded=try {
                    if (original==null) VaultModel.open(bytes,key)
                    else original.reopen(bytes)
                } catch (_:Exception) { throw SyncError("云端库无法解锁，请核对主密码或从锁定页另存下载") }
                if (original!=null && loaded.db.content.group.uuid!=original.db.content.group.uuid)
                    throw SyncError("不同密码库，请从锁定页另存下载")
                if (id!=generation) throw SyncError("已锁定")
                documents.write(uri,if (dest==null) before else ByteArray(0),bytes)
            }
            result to loaded
        },failure={ error ->
            val reason=when(error) {
                is SyncError -> error.message.orEmpty()
                is com.thegrizzlylabs.sardineandroid.impl.SardineException -> when(error.statusCode) {
                    401,403 -> "请检查账号、应用密码和目录权限"
                    429 -> "请求过于频繁，请稍后重试"
                    else -> "云端请求失败，请稍后重试"
                }
                else -> "无法连接坚果云，请检查网络和授权"
            }
            if (original==null) { unlockPage(); toast(reason) }
            else {
                syncStatus="同步暂停 · "+reason
                library()
            }
        }) { (result,loaded) ->
            if (result.action=="conflict") {
                if (original==null) {
                    unlockPage()
                    toast("请在原设备上处理多版本冲突")
                } else if (automatic) {
                    syncStatus="存在同步冲突 · 点此处理"
                    library()
                } else {
                    val body=heading("存在不同版本") { library() }
                    body.put(label("已保留本机和云端文件。请先核对修改，本次不会自动合并。",16,ink,true),24)
                    if (base.isEmpty()) {
                        body.put(label("首次连接发现已有云端库。请锁定后选择「从坚果云下载」，或换个同步名。",15,muted))
                    } else {
                        if (result.heads.size==1) body.put(button("备份本机，使用云端版本",true) {
                            synchronize(a,take=result.heads)
                        },18)
                        body.put(button("将本机发布为新版，保留云端旧版") {
                            synchronize(a,force=result.heads)
                        },16)
                    }
                }
            } else {
                location=uri
                if (dest!=null) rememberSelection(uri)
                creating=false
                db=loaded
                snapshot=result.bytes ?: before
                filter=0
                syncStatus="坚果云 · "+when (result.action) {
                    "push" -> "已上传"
                    "pull" -> "已下载"
                    else -> "已同步"
                }
                runCatching { CloudSettings(this,uri,loaded!!).remember(a,result.name) }
                    .onFailure { syncStatus="同步完成，未能保存授权" }
                library()
            }
        }
    }

    private fun spinner(names:List<String>, index:Int) = Spinner(this).apply {
        adapter=ArrayAdapter(this@MainActivity,android.R.layout.simple_spinner_dropdown_item,names)
        minimumHeight=dp(48)
        setSelection(index)
    }

    private fun library() {
        val model=db ?: return
        val body=page(false) { lock() }
        val icons=android.util.LruCache<UUID,android.graphics.Bitmap>(32)
        body.put(row().apply {
            put(label("青屿",26,ink,true),0,1f)
            put(button("同步") { cloudPage() },4)
            put(button("新建分类") { category() })
            put(button("锁定") { lock() })
        },0)
        if (syncStatus.isNotEmpty()) body.put(label(syncStatus,13,muted).apply { setOnClickListener { cloudPage() } },4)
        val search=input("搜索名称、账号、分类或网址",query)
        body.put(search,12)
        val names=listOf("全部条目","我的收藏","私密笔记")+model.groups.mapIndexed { i,g -> if (i==0) "未分类" else g.name }
        val selector=spinner(names,filter)
        val count=label("",14,muted)
        body.put(row().apply {
            put(selector,0,1f)
            put(count)
        },2)
        val list=ListView(this).apply {
            divider=null
            dividerHeight=dp(8)
            isVerticalScrollBarEnabled=false
        }
        val empty=label("暂无条目",16,muted).apply { gravity=Gravity.CENTER }
        body.put(FrameLayout(this).apply { addView(empty); addView(list) },0,1f,0)
        list.emptyView=empty
        body.put(row().apply {
            put(button("新建密码",true) { editor(null,false) },0,1f)
            put(button("私密笔记") { editor(null,true) },10,1f)
        },12)
        var items=listOf<Record>()
        val adapter=object:BaseAdapter() {
            override fun getCount()=items.size
            override fun getItem(position:Int)=items[position]
            override fun getItemId(position:Int)=position.toLong()
            override fun getView(position:Int,convertView:View?,parent:ViewGroup):View {
                val r=getItem(position)
                return row().apply {
                    background=box(white)
                    setPadding(dp(12),dp(12),dp(12),dp(12))
                    val logo=icons.get(r.item.uuid) ?: logos.icon(model,r)?.also { icons.put(r.item.uuid,it) }
                    if (logo!=null) put(ImageView(this@MainActivity).apply {
                        minimumWidth=dp(40)
                        maxWidth=dp(40)
                        adjustViewBounds=true
                        setImageBitmap(logo)
                    },0,height=dp(40))
                    else put(label(if (r.isNote) "记" else r.title.take(1).ifEmpty { "密" },18,jade,true).apply {
                        gravity=Gravity.CENTER
                        minWidth=dp(40)
                        background=box(if (r.isNote) 0xffffedbf.toInt() else mint,13)
                    },0,height=dp(40))
                    put(column().apply {
                        put(label((if (r.favorite) "★  " else "")+r.title,16,ink,true).apply { maxLines=2 },0)
                        put(label(if (r.isNote) "私密笔记" else r.account.ifEmpty { "无账号" },13,muted).apply { maxLines=1 },3)
                    },10,1f)
                    val value=if (r.isNote) r.notes else r.secret
                    if (value.isNotEmpty()) put(button(if (r.isNote) "复制" else "复制密码") { copy(value) })
                    setOnClickListener { detail(r) }
                }
            }
        }
        list.adapter=adapter
        fun refresh() {
            items=model.records.filter {
                it.matches(query.trim()) && when(filter) {
                    0 -> true
                    1 -> it.favorite
                    2 -> it.isNote
                    else -> model.groups[filter-3].uuid==it.group.uuid
                }
            }
            count.text=items.size.toString()+" 项"
            empty.text=if (query.isEmpty()) "暂无条目" else "未找到匹配项"
            adapter.notifyDataSetChanged()
        }
        selector.onItemSelectedListener=object:AdapterView.OnItemSelectedListener {
            override fun onItemSelected(parent:AdapterView<*>,view:View?,position:Int,id:Long) {
                filter=position
                refresh()
            }
            override fun onNothingSelected(parent:AdapterView<*>) {}
        }
        search.addTextChangedListener(object:TextWatcher {
            override fun beforeTextChanged(s:CharSequence?,start:Int,count:Int,after:Int) {}
            override fun onTextChanged(s:CharSequence?,start:Int,before:Int,count:Int) {}
            override fun afterTextChanged(s:Editable?) { query=s.toString(); refresh() }
        })
        refresh()
    }

    private fun heading(title:String, previous:()->Unit) = page(previous=previous).apply {
        put(row().apply {
            put(button("返回",click=previous),0)
            put(label(title,20,ink,true),14,1f)
        })
    }
    private fun category() {
        val model=db ?: return
        val body=heading("新建分类") { library() }
        val name=input("分类名称")
        body.put(name,24)
        body.put(label("创建后，点开已有条目，进入「编辑」即可更改分类。",14,muted))
        body.put(button("创建分类",true) {
            val s=name.text.toString().trim()
            if (s.isEmpty() || s=="未分类" || model.groups.any { it.name==s }) toast("请输入未使用的分类名称")
            else save(model.addGroup(s))
        },18)
    }

    private fun detail(r:Record) {
        val model=db ?: return
        val body=heading(if (r.isNote) "私密笔记" else "密码详情") { library() }
        body.put(label(r.title,24,ink,true),22)
        body.put(label(if (r.group.uuid==model.groups.first().uuid) "未分类" else r.group.name,14,jade))
        fun field(name:String,value:String,secret:Boolean=false) {
            if (value.isEmpty()) return
            val text=label(if (secret) "••••••••" else value,16,ink,true)
            body.put(column().apply {
                background=box(white)
                setPadding(dp(16),dp(12),dp(16),dp(16))
                put(row().apply {
                    put(label(name,14,muted),0,1f)
                    var visible=false
                    if (secret) {
                        val show=button("显示") {}
                        show.setOnClickListener {
                            visible=!visible
                            show.text=if (visible) "隐藏" else "显示"
                            text.text=if (visible) value else "••••••••"
                        }
                        put(show)
                    }
                    put(button("复制") { copy(value) })
                },0)
                put(text)
            },12)
        }
        if (!r.isNote) {
            field("账号",r.account)
            field("密码",r.secret,true)
            field("网址",r.url)
        }
        field(if (r.isNote) "笔记正文" else "备注",r.notes,true)
        body.put(button("编辑",true) { editor(r,r.isNote) },22)
        body.put(button("移至回收站") {
            val confirm=heading("确认移至回收站？") { detail(r) }
            confirm.put(label(r.title,20,ink,true),22)
            confirm.put(label("之后可在桌面端恢复。",14,muted))
            confirm.put(button("确认移至回收站",true) { save(model.trash(r)) },18)
        })
    }

    private fun editor(r:Record?,note:Boolean) {
        val model=db ?: return
        val body=heading(if (r!=null) "编辑" else if (note) "新建私密笔记" else "新建密码") {
            if (r==null) library() else detail(r)
        }
        val title=input("名称",r?.title.orEmpty())
        val user=input("账号",r?.account.orEmpty())
        val password=input("密码",r?.secret.orEmpty(),true)
        val url=input("网址（可选）",r?.url.orEmpty())
        val notes=input(if (note) "笔记正文" else "备注（可选）",r?.notes.orEmpty(),multi=true)
        val fav=CheckBox(this).apply { text="加入收藏"; isChecked=r?.favorite==true }
        val groups=spinner(model.groups.mapIndexed { i,g -> if(i==0) "未分类" else g.name },
            if (r==null) (filter-3).coerceAtLeast(0) else model.groups.indexOf(r.group))
        body.put(title,22)
        if (!note) {
            body.put(user)
            body.put(password)
            body.put(row().apply {
                put(button("生成强密码") {
                    val pool="ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz23456789!@#$%*-_"
                    val random=java.security.SecureRandom()
                    password.setText((1..22).map { pool[random.nextInt(pool.length)] }.joinToString(""))
                },0,1f)
                put(button("复制") { copy(password.text.toString()) })
                put(CheckBox(this@MainActivity).apply {
                    text="显示"
                    setOnCheckedChangeListener { _,checked ->
                        password.transformationMethod=if (checked) null else PasswordTransformationMethod.getInstance()
                    }
                })
            })
            body.put(url)
        }
        body.put(notes)
        body.put(label("分类",14,muted),16)
        body.put(groups,0)
        body.put(fav,0)
        body.put(button("保存",true) {
            if (title.text.isBlank() || (note && notes.text.isEmpty())) toast("请填写名称和必要内容")
            else save(model.save(r,model.groups[groups.selectedItemPosition],title.text.toString(),
                user.text.toString(),password.text.toString(),notes.text.toString(),url.text.toString(),note,fav.isChecked))
        },14)
    }
}
