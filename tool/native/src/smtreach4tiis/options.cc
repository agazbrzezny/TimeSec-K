#include <cassert>
#include "options.h"

bool Options::_initialPath = false;
bool Options::_actionFirst = false;
bool Options::_onlyLast = false;
bool Options::_weaklyMonotonic = false;

bool Options::initialised = false;

void Options::init(bool initialPath, bool actionFirst, bool onlyLast, bool weaklyMonotonic)
{
    assert(initialised == false);
    Options::_initialPath = initialPath;
    Options::_actionFirst = actionFirst;
    Options::_onlyLast = onlyLast;
    Options::_weaklyMonotonic = weaklyMonotonic;
    initialised = true;
}

bool Options::initialPath()
{
    assert(initialised == true);
    return Options::_initialPath;
}

bool Options::actionFirst()
{
    assert(initialised == true);
    return Options::_actionFirst;
}

bool Options::onlyLast()
{
    assert(initialised == true);
    return Options::_onlyLast;
}

bool Options::weaklyMonotonic()
{
    assert(initialised == true);
    return Options::_weaklyMonotonic;
}

