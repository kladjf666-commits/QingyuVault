package io.github.qingyu

import android.content.Context
import android.net.Uri
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import android.util.Base64
import org.json.JSONObject
import java.security.KeyStore
import java.security.MessageDigest
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec

/** One authorization per document and KDBX root. No master password is persisted. */
class CloudSettings(context:Context, uri:Uri, model:VaultModel) {
    private val prefs=context.getSharedPreferences("nutstore",Context.MODE_PRIVATE)
    private fun hash(s:String)=Base64.encodeToString(MessageDigest.getInstance("SHA-256")
        .digest(s.toByteArray()),Base64.NO_WRAP)
    private val id=hash("$uri\n"+model.db.content.group.uuid)
    private fun slot(a:CloudAccount)=hash(id+"\n"+a.user+"\n"+a.folder)
    private fun key():SecretKey {
        val alias="Qingyu.Nutstore.v1"
        val store=KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
        (store.getKey(alias,null) as? SecretKey)?.let { return it }
        val generator=KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES,"AndroidKeyStore")
        generator.init(KeyGenParameterSpec.Builder(alias,
            KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT)
            .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
            .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE).build())
        return generator.generateKey()
    }
    fun base(a:CloudAccount)=prefs.getString(slot(a),"").orEmpty()
    fun forget() { check(prefs.edit().remove(id).commit()) }
    fun account():CloudAccount? {
        val data=Base64.decode(prefs.getString(id,null) ?: return null, Base64.NO_WRAP)
        val cipher=Cipher.getInstance("AES/GCM/NoPadding")
        cipher.init(Cipher.DECRYPT_MODE,key(),GCMParameterSpec(128,data,0,12))
        cipher.updateAAD(id.toByteArray())
        val obj=JSONObject(String(cipher.doFinal(data,12,data.size-12),Charsets.UTF_8))
        return CloudAccount(obj.getString("user"),obj.getString("token"),obj.getString("name"),true)
    }
    fun remember(a:CloudAccount,name:String) {
        val edit=prefs.edit().putString(slot(a),name)
        if (a.auto) {
            val plain=JSONObject().put("user",a.user).put("token",a.password).put("name",a.name)
            val cipher=Cipher.getInstance("AES/GCM/NoPadding")
            cipher.init(Cipher.ENCRYPT_MODE,key())
            cipher.updateAAD(id.toByteArray())
            val value=cipher.iv+cipher.doFinal(plain.toString().toByteArray())
            edit.putString(id,Base64.encodeToString(value,Base64.NO_WRAP))
        } else edit.remove(id)
        check(edit.commit())
    }
}
