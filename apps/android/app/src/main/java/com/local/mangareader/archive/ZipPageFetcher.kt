package com.local.mangareader.archive

import coil.ImageLoader
import coil.decode.DataSource
import coil.decode.ImageSource
import coil.fetch.Fetcher
import coil.fetch.SourceResult
import coil.key.Keyer
import coil.request.Options
import okio.buffer
import okio.source

data class ComicPage(val session: PageSession, val index: Int)

class ComicPageKeyer : Keyer<ComicPage> {
    override fun key(data: ComicPage, options: Options) = "${data.session.comic.fingerprint}:${data.session.names[data.index]}"
}

class ComicPageFetcher(private val page: ComicPage, private val options: Options) : Fetcher {
    override suspend fun fetch() = SourceResult(
        source = ImageSource(page.session.open(page.index).source().buffer(), options.context),
        mimeType = null, dataSource = DataSource.DISK)
    class Factory : Fetcher.Factory<ComicPage> {
        override fun create(data: ComicPage, options: Options, imageLoader: ImageLoader): Fetcher = ComicPageFetcher(data, options)
    }
}
