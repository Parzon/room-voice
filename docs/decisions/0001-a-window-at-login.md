# 1. At login a Terminal window opens, not a hidden service

Date: 2026-12-29

**Situation.** On a Mac a program that starts by itself is usually a launchd agent without a window. macOS gives a program without permission for the microphone zeros instead of an error, and asks for the permission only in the name of an app that the owner can see.

**Choice.** launchd opens Terminal, and Terminal runs the program. The owner sees at any time whether it listens, mutes it with one key, and the permission belongs to Terminal, for which macOS asks in the usual way.

**Rejected.** A hidden agent: no key, no screen, and a permission question that may never appear. An app of our own with a menu: needs Xcode and a signature, and could not be tried without a Mac. It would be the nicer second step.

**Cost.** The window has to stay open, and every program that is run in Terminal may use the microphone from then on.
