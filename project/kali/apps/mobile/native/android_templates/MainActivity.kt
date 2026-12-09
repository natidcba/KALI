package com.negusdigital.kali

import android.content.Intent
import android.content.pm.PackageManager
import android.os.Build
import io.flutter.embedding.android.FlutterActivity
import io.flutter.embedding.engine.FlutterEngine
import io.flutter.plugin.common.MethodChannel

class MainActivity : FlutterActivity() {
    private val channelName = "com.negusdigital.kali/installed_apps"

    override fun configureFlutterEngine(flutterEngine: FlutterEngine) {
        super.configureFlutterEngine(flutterEngine)
        MethodChannel(flutterEngine.dartExecutor.binaryMessenger, channelName)
            .setMethodCallHandler { call, result ->
                when (call.method) {
                    "listLaunchableApps" -> {
                        try {
                            result.success(listLaunchableApps())
                        } catch (error: Exception) {
                            result.error("APP_LIST_FAILED", error.message, null)
                        }
                    }
                    "launchApp" -> {
                        val packageName = call.argument<String>("packageName")?.trim()
                        if (packageName.isNullOrEmpty()) {
                            result.error("INVALID_PACKAGE", "A package name is required.", null)
                            return@setMethodCallHandler
                        }
                        try {
                            val launchable = listLaunchableApps().any {
                                (it["packageName"] as? String) == packageName
                            }
                            if (!launchable) {
                                result.error("APP_NOT_AVAILABLE", "That app is not visible as a launchable app.", null)
                                return@setMethodCallHandler
                            }
                            val launchIntent = packageManager.getLaunchIntentForPackage(packageName)
                            if (launchIntent == null) {
                                result.error("NO_LAUNCH_INTENT", "Android did not provide a launch action for this app.", null)
                            } else {
                                launchIntent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
                                startActivity(launchIntent)
                                result.success(true)
                            }
                        } catch (error: Exception) {
                            result.error("APP_LAUNCH_FAILED", error.message, null)
                        }
                    }
                    else -> result.notImplemented()
                }
            }
    }

    @Suppress("DEPRECATION")
    private fun listLaunchableApps(): List<Map<String, String>> {
        val launcherIntent = Intent(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_LAUNCHER)
        val activities = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
            packageManager.queryIntentActivities(
                launcherIntent,
                PackageManager.ResolveInfoFlags.of(0L)
            )
        } else {
            packageManager.queryIntentActivities(launcherIntent, 0)
        }

        return activities.mapNotNull { info ->
            val activity = info.activityInfo ?: return@mapNotNull null
            val appInfo = activity.applicationInfo ?: return@mapNotNull null
            val label = appInfo.loadLabel(packageManager)?.toString()?.trim().orEmpty()
            val packageName = activity.packageName?.trim().orEmpty()
            if (label.isEmpty() || packageName.isEmpty()) return@mapNotNull null
            mapOf("label" to label, "packageName" to packageName)
        }.distinctBy { it["packageName"] }
            .sortedBy { it["label"]?.lowercase() ?: "" }
    }
}
