package dev.cortex.app

import android.util.Log
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.produceState
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.lifecycle.compose.LocalLifecycleOwner
import androidx.lifecycle.flowWithLifecycle
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.flowOf
import kotlinx.coroutines.withContext

sealed interface Load<out T> {
    data object Loading : Load<Nothing>
    data class Failed(val retry: () -> Unit) : Load<Nothing>
    data class Ready<T>(val value: T) : Load<T>
}

/**
 * Reads from the database, away from the main thread, and again after each of [changes] while the app is visible.
 * With other [keys] the old value stays until the new one is there, so that nothing flickers.
 */
@Composable
fun <T> load(vararg keys: Any?, changes: Flow<Any> = flowOf(Unit), read: suspend () -> T): Load<T> {
    var attempt by remember { mutableIntStateOf(0) }
    val lifecycle = LocalLifecycleOwner.current.lifecycle
    val state by produceState<Load<T>>(Load.Loading, *keys, attempt) {
        changes.flowWithLifecycle(lifecycle).collect {
            value = try {
                Load.Ready(withContext(Dispatchers.IO) { read() })
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                Log.w("Cortex", "Loading failed: ${e.javaClass.name}")
                Load.Failed { attempt++ }
            }
        }
    }
    return state
}
