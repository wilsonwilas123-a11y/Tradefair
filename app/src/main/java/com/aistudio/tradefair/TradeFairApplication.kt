package com.aistudio.tradefair

import android.app.Application
import com.aistudio.tradefair.data.TradeFairRepository
import com.aistudio.tradefair.data.local.PreferencesRepository
import com.aistudio.tradefair.data.local.TradeFairDatabase
import com.aistudio.tradefair.data.remote.MotionTelemetryCollector
import com.aistudio.tradefair.data.remote.PlayIntegrityManager
import com.aistudio.tradefair.data.remote.SecureTokenVault
import com.aistudio.tradefair.data.remote.TradeFairApiClient

class AppContainer(application: Application) {
    private val database by lazy { TradeFairDatabase.getInstance(application) }
    val repository by lazy { TradeFairRepository(database.dao()) }
    val preferences by lazy { PreferencesRepository(application) }
    val tokenVault by lazy { SecureTokenVault(application) }
    val motionCollector by lazy { MotionTelemetryCollector(application) }
    val playIntegrityManager by lazy { PlayIntegrityManager(application, tokenVault) }
    val apiClient by lazy { TradeFairApiClient(tokenVault, motionCollector, playIntegrityManager) }
}

class TradeFairApplication : Application() {
    lateinit var container: AppContainer
        private set

    override fun onCreate() {
        super.onCreate()
        container = AppContainer(this)
        container.motionCollector.start()
    }
}
