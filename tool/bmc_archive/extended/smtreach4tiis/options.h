#ifndef OPTIONS_H
#define OPTIONS_H

class Options
{
public:
    static void init(
        bool initialPath = false, bool actionFirst = false, bool onlyLast = false, bool weaklyMonotonic = false);

    static bool initialPath();
    static bool actionFirst();
    static bool onlyLast();
    static bool weaklyMonotonic();
private:
    static bool _initialPath;
    static bool _actionFirst;
    static bool _onlyLast;
    static bool _weaklyMonotonic;
private:
    static bool initialised;
};

#endif

