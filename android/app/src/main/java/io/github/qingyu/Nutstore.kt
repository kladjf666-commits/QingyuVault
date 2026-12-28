package io.github.qingyu

import com.thegrizzlylabs.sardineandroid.impl.OkHttpSardine
import com.thegrizzlylabs.sardineandroid.impl.SardineException
import okhttp3.Credentials
import okhttp3.OkHttpClient
import java.io.ByteArrayOutputStream
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.security.MessageDigest
import java.util.concurrent.TimeUnit

class SyncError(msg:String): Exception(msg)
class CloudAccount(val user:String, val password:String, val name:String, val auto:Boolean) {
    init {
        if (user.isBlank() || ':' in user || password.isBlank()) throw SyncError("请填写账号和应用密码")
        if (!name.matches(Regex("[a-zA-Z0-9_-]{1,32}"))) throw SyncError("同步名限 1 至 32 位英文字母、数字、横线或下划线")
    }
    val folder="QingyuVault-"+name.lowercase()
}

private val pattern=Regex("""q[0-9a-f]{32}(?:-[0-9a-f]{32}){0,5}\.pqc""")
private val legacy=Regex(pattern.pattern.replace("pqc","kdbx"))
private fun upgraded(name:String)=if (legacy.matches(name)) name.dropLast(5)+".pqc" else name
private val magic=byteArrayOf(3,-39,-94,-102,103,-5,75,-75)
private fun checkBytes(data:ByteArray) {
    if (data.size !in 12..LIMIT || !data.copyOfRange(0,8).contentEquals(magic) ||
        data[10].toInt()!=4 || data[11].toInt()!=0)
        throw SyncError("仅同步 16 MiB 以内的加密 KDBX 4 文件")
}

/** Only bytes authenticated by Kotpass may enter the upload path. */
class EncryptedSnapshot(internal val model:VaultModel,source:ByteArray) {
    private val bytes:ByteArray
    init {
        checkBytes(source)
        bytes=source.copyOf()
        if (!model.authenticated(bytes)) throw SyncError("密码库未通过验证，已阻止上传")
        // Check outer framing only. Do not send annotations or trailing bytes ignored by readers.
        try {
            val input=ByteBuffer.wrap(bytes).order(ByteOrder.LITTLE_ENDIAN)
            input.position(12)
            val seen=mutableSetOf<Int>()
            while (true) {
                val tag=input.get().toInt()
                val size=input.int
                require(size in 0..input.remaining() && seen.add(tag) && tag in setOf(0,2,3,4,7,11,12))
                if (tag==0) {
                    require(size==4 && input.int==0x0a0d0a0d)
                    break
                }
                if (tag==12) {
                    require(size==3 && input.short.toInt()==256 && input.get().toInt()==0)
                } else input.position(input.position()+size)
            }
            input.position(input.position()+64)
            while (true) {
                input.position(input.position()+32)
                val count=input.int
                if (count==0) break
                require(count in 1..input.remaining())
                input.position(input.position()+count)
            }
            require(!input.hasRemaining())
        } catch (_:Exception) { throw SyncError("文件有多余公开字段或尾部内容，已阻止上传") }
    }
    fun copyBytes()=bytes.copyOf()
}

private fun revision(data:ByteArray,parents:List<String>):String {
    checkBytes(data)
    val suffix=parents.sorted().joinToString("") { "-"+it.substring(1,33) }
    val md=MessageDigest.getInstance("SHA-256")
    md.update((suffix+"\u0000").toByteArray())
    return "q"+md.digest(data).take(16).joinToString("") { "%02x".format(it) }+suffix+".pqc"
}

private fun parents(name:String) = name.dropLast(4).split("-").drop(1)
private fun matches(name:String,bytes:ByteArray)=pattern.matches(name) &&
    revision(bytes, parents(name).map { "q"+it })==name

private fun tips(names:Set<String>):List<String> {
    if (names.size>=500) throw SyncError("已达安全上限，请在两端换用新同步名")
    if (names.any { !pattern.matches(it) }) throw SyncError("目录有未知文件，请检查坚果云或更换同步名")
    val refs=names.flatMap { parents(it) }.toSet()
    val ids=names.map { it.substring(1,33) }.toSet()
    val heads=names.filter { it.substring(1,33) !in refs }.sorted()
    if (!ids.containsAll(refs) || ids.size!=names.size || (names.isNotEmpty() && heads.isEmpty()) || heads.size>5)
        throw SyncError("云端历史不完整或分支过多，已暂停同步")
    return heads
}

class CloudResult(val action:String,val name:String="",val bytes:ByteArray?=null,
                  val heads:List<String> = emptyList())

class Nutstore internal constructor(account:CloudAccount, endpoint:String, builder:OkHttpClient.Builder,
        private val active:()->Boolean = { true },
        private val adapter:(ByteArray)->ByteArray? = SyncCrypto::native) {
    constructor(account:CloudAccount,active:()->Boolean={true}):
        this(account,"https://dav.jianguoyun.com/dav/",OkHttpClient.Builder(),active)
    init { require(endpoint.startsWith("https://")) }
    private val folder=account.folder
    private val url=endpoint+folder+"/"
    private val client=OkHttpSardine(builder
        .followRedirects(false).followSslRedirects(false).retryOnConnectionFailure(false)
        .callTimeout(35,TimeUnit.SECONDS)
        .addInterceptor { chain ->
            val request=chain.request()
            require(request.isHttps)
            val builder=request.newBuilder()
                .header("Authorization",Credentials.basic(account.user,account.password,Charsets.UTF_8))
                .header("Cache-Control","no-cache")
            if (request.method=="PUT") builder.header("If-None-Match","*")
            chain.proceed(builder.build())
        }.build())

    private fun list(create:Boolean):Set<String> {
        fun scan():Set<String> {
            val rows=client.list(url,1).map { it.name }
            if (folder !in rows) throw SyncError("无法确认云端目录，请稍后重试")
            return rows.filter { it!=folder }.toSet()
        }
        try { return scan() } catch (e:SardineException) {
            if (e.statusCode!=404) throw e
            if (!create) throw SyncError("未找到同步目录，请检查账号和同步名")
            try { client.createDirectory(url) } catch (mk:SardineException) {
                if (mk.statusCode!=405) throw mk
            }
            return scan()
        }
    }

    private fun get(name:String):ByteArray {
        require(pattern.matches(name) || legacy.matches(name))
        val out=ByteArrayOutputStream()
        client.get(url+name).use { input ->
            val buf=ByteArray(32768)
            while (true) {
                val n=input.read(buf)
                if (n<0) break
                if (n==0 || out.size()+n>LIMIT+65536) throw SyncError("密码库过大或文件读取失败")
                out.write(buf,0,n)
            }
        }
        return out.toByteArray()
    }

    private fun download(secret:ByteArray,name:String):ByteArray {
        val data=SyncCrypto.apply(false,secret,name,get(name),adapter)
        if (!matches(name,data)) throw SyncError("云端校验失败，本机文件未替换")
        return data
    }

    private fun upload(secret:ByteArray,name:String,bytes:ByteArray) {
        if (!matches(name,bytes)) throw SyncError("版本号与密码库不匹配")
        val packet=SyncCrypto.apply(true,secret,name,bytes,adapter)
        if (!active()) throw SyncError("已锁定，停止上传")
        client.put(url+name,packet,"application/octet-stream")
        val saved=get(name)
        if (!saved.contentEquals(packet) || !SyncCrypto.apply(false,secret,name,saved,adapter).contentEquals(bytes))
            throw SyncError("云端回读校验失败，请稍后重试")
    }

    private fun migrate(names:MutableSet<String>,snapshot:EncryptedSnapshot?,master:String,secret:ByteArray,
                        automatic:Boolean) {
        val pending=names.filter { legacy.matches(it) && upgraded(it) !in names }.sorted()
        if (pending.isEmpty()) return
        if (automatic) throw SyncError("有旧版快照，请先在两端升级，再手动同步以迁移")
        if (names.size+pending.size>=500) throw SyncError("旧版历史过多，请保留原目录并更换同步名")
        var root=snapshot?.model?.db?.content?.group?.uuid
        for (old in pending) {
            if (!active()) throw SyncError("已锁定，停止迁移")
            val name=upgraded(old)
            val data=get(old)
            if (!matches(name,data)) throw SyncError("旧版文件校验失败，已停止迁移")
            try {
                val model=snapshot?.model?.reopen(data) ?: VaultModel.open(data,master)
                EncryptedSnapshot(model,data)
                val id=model.db.content.group.uuid
                require(root==null || root==id)
                root=id
            } catch (_:Exception) {
                throw SyncError("旧版本无法验证，请保留历史并换新同步名")
            }
            upload(secret,name,data)
            names.add(name)
        }
        if (list(false)!=names) throw SyncError("迁移期间云端有变化，请重新同步")
    }

    fun exchange(snapshot:EncryptedSnapshot?=null, base:String="", force:List<String> = emptyList(),
                 take:List<String> = emptyList(), automatic:Boolean=false,master:String=""):CloudResult {
        val data=snapshot?.copyBytes()
        val secret=snapshot?.model?.syncSecret ?: SyncCrypto.secret(master)
        val all=list(data!=null && base.isEmpty() && !automatic).toMutableSet()
        val previous=upgraded(base)
        if (base.isNotEmpty() && base !in all && previous !in all) throw SyncError("上次同步版本已丢失，请核对云端历史")
        tips(all.map(::upgraded).toSet())
        migrate(all,snapshot,master,secret,automatic)
        val names=all.filter { pattern.matches(it) }.toSet()
        val heads=tips(names)
        if ((force.isNotEmpty() && force!=heads) || (take.isNotEmpty() && take!=heads))
            throw SyncError("确认期间云端有变化，请重新同步")
        if (previous.isNotEmpty() && previous !in names) throw SyncError("上次同步版本已丢失，请核对云端历史")
        if (heads.isEmpty() && (previous.isNotEmpty() || data==null || automatic)) throw SyncError("云端没有可下载的库")
        if (heads.size==1) {
            val top=heads.first()
            if (data!=null && matches(top,data)) {
                if (!automatic && !download(secret,top).contentEquals(data)) throw SyncError("云端版本校验失败")
                return CloudResult("same",top)
            }
            if (data==null || take.isNotEmpty() || (force.isEmpty() && previous.isNotEmpty() && matches(previous,data)))
                return CloudResult("pull",top,download(secret,top))
        }
        if (heads.isNotEmpty() && force.isEmpty() && (heads.size>1 || previous!=heads.first()))
            return CloudResult("conflict",heads=heads)
        if (data==null) throw SyncError("请在已同步设备上处理冲突")
        if (all.size>=499) throw SyncError("已保留 499 个版本，请更换同步名后继续上传")
        val name=revision(data,heads)
        upload(secret,name,data)
        if (tips(list(false).map(::upgraded).toSet())!=listOf(name))
            throw SyncError("未确认上传或有并发修改，请再次同步")
        return CloudResult("push",name)
    }
}
