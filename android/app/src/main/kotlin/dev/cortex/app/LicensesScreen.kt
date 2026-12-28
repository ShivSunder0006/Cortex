package dev.cortex.app

import android.content.res.AssetManager
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.material3.*
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import org.json.JSONArray

/** Something in the app that others made. @param text file with the whole license, or null if there is none to show */
data class Component(val name: String, val about: String, val license: String, val text: String?)

/** The build checks that this list covers every library, see `checkLicenses` in build.gradle.kts. */
fun components(assets: AssetManager): List<Component> {
    val list = JSONArray(assets.open("licenses/list.json").bufferedReader().use { it.readText() })
    return List(list.length()) { i ->
        val item = list.getJSONObject(i)
        Component(item.getString("name"), item.getString("about"), item.getString("license"), if (item.isNull("text")) null else item.getString("text"))
    }
}

fun licenseText(assets: AssetManager, file: String): List<String> =
    licenseParagraphs(assets.open("licenses/$file").bufferedReader().use { it.readText() })

/** The files are made for a wide screen, with indents, rules and short lines. The words stay as they are. */
fun licenseParagraphs(text: String): List<String> {
    val lines = text.lines().map { it.trim().replace(Regex("\\s+"), " ") }.filterNot { line -> line.length > 9 && line.all { it == '=' || it == '-' } }
    return joinPrintedLines(lines.joinToString("\n")).split(Regex("\n{2,}")).map { it.trim() }.filter { it.isNotEmpty() }
}

@Composable
fun LicensesScreen(state: Load<List<Component>>, onBack: () -> Unit, onOpen: (Component) -> Unit) = LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(bottom = 28.dp)) {
    item {
        IconButton(onBack, Modifier.padding(8.dp)) { Icon(Icons.Back, stringResource(R.string.back)) }
        Column(Modifier.padding(horizontal = Side).padding(bottom = 16.dp), Arrangement.spacedBy(12.dp)) {
            ScreenTitle(stringResource(R.string.licenses))
            Text(stringResource(R.string.licenses_about))
        }
    }
    when (state) {
        Load.Loading -> item { Waiting() }
        is Load.Failed -> item { Failed(state.retry) }
        is Load.Ready -> items(state.value, { it.name }) { component ->
            val open = if (component.text == null) Modifier.semantics(mergeDescendants = true) {} else Modifier.clickable(role = Role.Button) { onOpen(component) }
            Column(open.fillMaxWidth().heightIn(min = 72.dp).padding(Side, 12.dp), Arrangement.spacedBy(2.dp)) {
                Text(component.name, style = MaterialTheme.typography.titleMedium)
                Quiet(component.about)
                Quiet(component.license)
            }
        }
    }
}

@Composable
fun LicenseScreen(name: String, state: Load<List<String>>, onBack: () -> Unit) = SelectionContainer {
    LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(bottom = 28.dp)) {
        item {
            IconButton(onBack, Modifier.padding(8.dp)) { Icon(Icons.Back, stringResource(R.string.back)) }
            ScreenTitle(name, Modifier.padding(horizontal = Side).padding(bottom = 16.dp))
        }
        when (state) {
            Load.Loading -> item { Waiting() }
            is Load.Failed -> item { Failed(state.retry) }
            is Load.Ready -> items(state.value) { Text(it, Modifier.padding(Side, 6.dp), style = MaterialTheme.typography.bodyMedium) }
        }
    }
}
