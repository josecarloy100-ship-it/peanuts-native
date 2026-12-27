package dev.nxnative.android;

/**
 * PEANUTS: safe mode's words and its transport (I70/I13, android/README.md "When the game stops unexpectedly"). The crash-loop notice's
 * <b>Safe mode</b> button asks here's question, and the answer rides the start's intent: {@link #EXTRA} says the start is a safe one and
 * {@link #EXTRA_STEP} the rung it runs at (GameActivity.safeRung). Pure Java on purpose — the strings and the extra's name are all a
 * start needs to know, and {@code SafeLaunchJvmTest} runs them on a JVM.
 */
final class SafeLaunch {
    private SafeLaunch() {}

    /** The intent's extra that says a start is safe (a boolean) */
    static final String EXTRA = "safe";

    /** The intent's extra that carries the rung a safe start runs at (an int, at least 1: SafeMode.rung's) */
    static final String EXTRA_STEP = "safe_step";

    /** The question before a safe start: what it is for (a crash loop), what it runs, and that nothing is kept of it */
    static final String ASK_MESSAGE = "This game is in a crash loop: it died at start after start. "
            + "Safe mode runs it once with plain settings — the system's own driver, the game's own frame rate, its own pack. "
            + "Nothing is changed: the next start is the usual one.";

    static final String ASK_YES = "Run safe";
    static final String ASK_NO = "Cancel";

    /** The notice's sentence for a game that died too many times (the count's own words come from SafeMode.what) */
    static String diedTooMany(String name) {
        String n = name == null || name.isEmpty() || name.equals("null") ? "The game" : name;
        return n + " died several times in a row. Safe mode can run it once in safe mode with plain settings; nothing is changed.";
    }

    /** The ladder's question for one rung: it names the game, what that rung drops, and that nothing is changed */
    static String ladderMessage(String name, int rung) {
        String n = name == null || name.isEmpty() || name.equals("null") ? "the game" : name;
        return "Run " + n + " once at rung " + rung + " of the safe ladder? " + SafeMode.drops(rung)
                + ". Nothing is changed: the next start is the usual one.";
    }
}