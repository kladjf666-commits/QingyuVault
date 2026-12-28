package io.github.qingyu

import app.keemobile.kotpass.cryptography.EncryptedValue
import app.keemobile.kotpass.database.*
import app.keemobile.kotpass.database.header.KdfParameters
import app.keemobile.kotpass.database.modifiers.*
import app.keemobile.kotpass.models.*
import java.io.ByteArrayOutputStream
import java.security.MessageDigest
import java.util.UUID

const val NOTE = "Qingyu.SecureNote"
const val FAVORITE = "Favorite"
const val LIMIT = 16 * 1024 * 1024

data class Record(val group: Group, val item: Entry) {
    val title get() = item.fields.title?.content.orEmpty()
    val account get() = item.fields.userName?.content.orEmpty()
    val secret get() = item.fields.password?.content.orEmpty()
    val notes get() = item.fields.notes?.content.orEmpty()
    val url get() = item.fields.url?.content.orEmpty()
    val isNote get() = NOTE in item.tags
    val favorite get() = FAVORITE in item.tags
    fun matches(query: String) = sequenceOf(title, account, group.name, url).any { it.contains(query, true) }
}

class VaultModel private constructor(val db: KeePassDatabase, internal val syncSecret:ByteArray) {
    init { require(db is KeePassDatabase.Ver4x) }
    private var verified:ByteArray?=null

    private fun bind(bytes:ByteArray) {
        verified=MessageDigest.getInstance("SHA-256").digest(bytes)
    }

    fun authenticated(bytes:ByteArray):Boolean =
        verified?.contentEquals(MessageDigest.getInstance("SHA-256").digest(bytes))==true

    fun reopen(bytes:ByteArray):VaultModel {
        require(bytes.size in 1..LIMIT)
        return VaultModel(KeePassDatabase.decode(bytes.inputStream(),db.credentials,validateHashes=true),syncSecret)
            .also { it.bind(bytes) }
    }
    val groups = buildList {
        fun visit(group: Group) {
            if (group.uuid == db.content.meta.recycleBinUuid) return
            add(group)
            group.groups.forEach(::visit)
        }
        visit(db.content.group)
    }
    val records = groups.flatMap { g -> g.entries.map { e -> Record(g,e) } }.sortedBy { it.title.lowercase() }

    fun save(old: Record?, group: Group, title: String, account: String, password: String,
             notes: String, url: String, note: Boolean, favorite: Boolean): VaultModel {
        require(title.isNotBlank())
        val base = old?.item ?: Entry(UUID.randomUUID())
        val fields = base.fields.toMutableMap()
        fields["Title"] = EntryValue.Plain(title.trim())
        fields["Notes"] = if (note) secureValue(notes) else EntryValue.Plain(notes)
        if (!note) {
            fields["UserName"] = EntryValue.Plain(account)
            fields["Password"] = secureValue(password)
            fields["URL"] = EntryValue.Plain(url)
        }
        val tags = base.tags.filterNot { it == NOTE || it == FAVORITE }.toMutableList()
        if (favorite) tags += FAVORITE
        if (note) tags += NOTE
        val updated = base.copy(fields = EntryFields(fields), tags = tags)
        var result = if (old == null) db.modifyGroup(group.uuid) { copy(entries = entries + updated) }
        else db.modifyEntry(base.uuid) { withHistory { updated } }
        if (old != null && group.uuid != old.group.uuid) result = result.moveEntry(base.uuid,group.uuid)
        return VaultModel(result,syncSecret)
    }

    fun addGroup(name: String): VaultModel {
        require(name.isNotBlank() && groups.none { it.name == name })
        val root = db.content.group
        return VaultModel(db.modifyGroup(root.uuid) {
            copy(groups = groups + Group(UUID.randomUUID(),name.trim()))
        },syncSecret)
    }

    fun trash(record: Record) = VaultModel(db.withRecycleBin { bin ->
        require(getGroup { it.uuid == bin } != null)
        moveEntry(record.item.uuid, bin)
    },syncSecret)

    fun seal(): ByteArray {
        // An unused recycle bin must be represented by the zero UUID for PyKeePass.
        val compatible = db.modifyMeta { copy(recycleBinUuid = recycleBinUuid ?: UUID(0,0)) }
        val bytes = ByteArrayOutputStream().also { compatible.encode(it) }.toByteArray()
        require(bytes.size <= LIMIT)
        // Validate the newly encrypted file before handing it to a document provider.
        val check = KeePassDatabase.decode(bytes.inputStream(),db.credentials)
        require(check.content.group.uuid == db.content.group.uuid)
        bind(bytes)
        return bytes
    }

    companion object {
        private fun secureValue(value:String) = EntryValue.Encrypted(EncryptedValue.fromString(value))
        private fun credentials(password:String) = Credentials.from(EncryptedValue.fromString(password))
        fun open(bytes: ByteArray, password: String): VaultModel {
            require(bytes.size in 1..LIMIT)
            return VaultModel(KeePassDatabase.decode(bytes.inputStream(),credentials(password),validateHashes=true),
                SyncCrypto.secret(password))
                .also { it.bind(bytes) }
        }
        fun create(password: String): VaultModel {
            require(password.length >= 10 && password.isNotBlank())
            val db = KeePassDatabase.Ver4x.create("青屿",Meta(name="青屿密码库"),credentials(password))
            val params = db.header.kdfParameters as KdfParameters.Argon2
            val kdf = params.copy(variant=KdfParameters.Argon2.Variant.Argon2id,
                memory=64UL*1024UL*1024UL,iterations=4UL)
            return VaultModel(db.copy(header=db.header.copy(kdfParameters=kdf)),SyncCrypto.secret(password))
        }
    }
}
