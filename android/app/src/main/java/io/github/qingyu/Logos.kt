package io.github.qingyu

import android.content.Context
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.util.Base64
import org.json.JSONObject

/** Local brand artwork and bounded embedded PNGs. No web requests. */
class Logos(context: Context) {
    private val catalog by lazy {
        context.assets.open("brands.json").bufferedReader().use { JSONObject(it.readText()) }
    }
    private val aliases by lazy {
        buildMap {
            for (key in catalog.keys()) {
                val names=catalog.getJSONArray(key).getJSONArray(0)
                for (i in 0 until names.length()) put(names.getString(i).lowercase(),key)
            }
        }
    }
    fun icon(db:VaultModel,record:Record): Bitmap? {
        val embedded=record.item.customIconUuid?.let { db.db.content.meta.customIcons[it]?.data }
        val bytes=embedded ?: run {
            val tag=record.item.tags.firstOrNull { it.startsWith("Qingyu.Icon.") }
            val key=tag?.removePrefix("Qingyu.Icon.") ?: aliases[record.title.lowercase()] ?: return null
            val encoded=catalog.optJSONArray(key)?.optString(2) ?: return null
            Base64.decode(encoded,Base64.DEFAULT)
        }
        if (bytes.size !in 8..700000) return null
        val opts=BitmapFactory.Options().apply { inJustDecodeBounds=true }
        BitmapFactory.decodeByteArray(bytes,0,bytes.size,opts)
        if (opts.outMimeType!="image/png" || opts.outWidth !in 1..1024 || opts.outHeight !in 1..1024) return null
        opts.inJustDecodeBounds=false
        opts.inSampleSize=(maxOf(opts.outWidth,opts.outHeight)/96).coerceAtLeast(1)
        return BitmapFactory.decodeByteArray(bytes,0,bytes.size,opts)
    }
}
