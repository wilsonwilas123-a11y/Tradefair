package com.aistudio.tradefair.data.remote

import android.content.Context
import android.hardware.Sensor
import android.hardware.SensorEvent
import android.hardware.SensorEventListener
import android.hardware.SensorManager
import android.os.Handler
import android.os.HandlerThread
import java.util.Locale
import kotlin.math.sqrt

/**
 * Captures live accelerometer and gyroscope readings on a dedicated background
 * [HandlerThread] (zero manifest permissions required) and retains the most
 * recent 10 scalar readings for inclusion in outgoing `X-TF-Motion` headers.
 */
class MotionTelemetryCollector(context: Context) : SensorEventListener {
    private val sensorManager =
        context.applicationContext.getSystemService(Context.SENSOR_SERVICE) as? SensorManager
    private val accelerometer: Sensor? = sensorManager?.getDefaultSensor(Sensor.TYPE_ACCELEROMETER)
    private val gyroscope: Sensor? = sensorManager?.getDefaultSensor(Sensor.TYPE_GYROSCOPE)

    private val lock = Any()
    private val readings = ArrayDeque<Float>(MAX_READINGS)

    @Volatile
    private var lastAccelMag: Float = 0f

    @Volatile
    private var lastGyroMag: Float = 0f

    private var handlerThread: HandlerThread? = null
    private var sensorHandler: Handler? = null
    private var started = false

    fun start() {
        synchronized(lock) {
            if (started) return
            val mgr = sensorManager ?: return
            val thread = HandlerThread("tf-motion-telemetry").apply { start() }
            val handler = Handler(thread.looper)
            handlerThread = thread
            sensorHandler = handler
            accelerometer?.let {
                mgr.registerListener(this, it, SensorManager.SENSOR_DELAY_GAME, handler)
            }
            gyroscope?.let {
                mgr.registerListener(this, it, SensorManager.SENSOR_DELAY_GAME, handler)
            }
            started = true
        }
    }

    fun stop() {
        synchronized(lock) {
            if (!started) return
            sensorManager?.unregisterListener(this)
            handlerThread?.quitSafely()
            handlerThread = null
            sensorHandler = null
            started = false
        }
    }

    override fun onSensorChanged(event: SensorEvent) {
        val values = event.values
        if (values.size < 3) return
        val mag = sqrt(values[0] * values[0] + values[1] * values[1] + values[2] * values[2])
        if (!mag.isFinite()) return

        when (event.sensor.type) {
            Sensor.TYPE_ACCELEROMETER -> lastAccelMag = mag
            Sensor.TYPE_GYROSCOPE -> lastGyroMag = mag
            else -> return
        }

        // Combine gravity/linear acceleration with rotational velocity into one live float reading
        val combined = lastAccelMag + (lastGyroMag * GYRO_SCALE)
        if (!combined.isFinite()) return

        synchronized(lock) {
            if (readings.size >= MAX_READINGS) {
                readings.removeFirst()
            }
            readings.addLast(combined)
        }
    }

    override fun onAccuracyChanged(sensor: Sensor?, accuracy: Int) = Unit

    /**
     * Returns a JSON array containing the last up to 10 live accelerometer/gyroscope
     * readings captured on the background thread (e.g. `[9.814210,...]`).
     */
    fun snapshotJsonArray(): String {
        val copy: List<Float> = synchronized(lock) {
            readings.toList()
        }
        return if (copy.isEmpty()) {
            "[]"
        } else {
            copy.joinToString(prefix = "[", postfix = "]", separator = ",") { reading ->
                String.format(Locale.US, "%.6f", reading)
            }
        }
    }

    companion object {
        private const val MAX_READINGS = 10
        private const val GYRO_SCALE = 10f
    }
}
