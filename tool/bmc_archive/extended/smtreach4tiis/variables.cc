#include <cassert>
#include "variables.h"
#include <iostream>

using std::string;
using std::to_string;

int Variables::LL = 0;
int Variables::k = 0;
int Variables::nrOfComp = 0;
bool Variables::shortNames = true;

void Variables::init(int LL, int k, int nrOfComp, bool shortNames)
{
    assert(LL > 0);
    assert(k >= 0);
    assert(nrOfComp > 0);
    Variables::LL = LL;
    Variables::k = k;
    Variables::nrOfComp = nrOfComp;
    Variables::shortNames = shortNames;
}

int Variables::getVarNr(int pathNr, int depth, int compNr)
{
    assert(pathNr >= 0 and pathNr < LL);
    assert(depth >= 0 and depth <= k);
    assert(compNr >= 0 and compNr < nrOfComp);
    int varNr = (pathNr * (k + 1) * nrOfComp) + (depth * nrOfComp) + compNr;
    return varNr;
}

int Variables::getVarNr(int pathNr, int depth)
{
    assert(pathNr >= 0 and pathNr < LL);
    assert(depth >= 0);
    int varNr = pathNr * (k + 1) + depth;
    return varNr;
}

int Variables::getGlobalTimeVarNr(int pathNr, int depth)
{
    assert(pathNr >= 0 and pathNr < LL);
    assert(depth >= 0);
    int varNr = pathNr * (k + k + 1) + depth;
    return varNr;
}

string Variables::getVar(string const& name, int pathNr, int depth, int compNr)
{
    if (shortNames) {
        int varNr = Variables::getVarNr(pathNr, depth, compNr);
        return name + to_string(varNr);
    } else {
        return name + "_" + to_string(pathNr) + "_" + to_string(depth) + "_" + to_string(compNr);
    }
}

string Variables::getGlobalTimeVar(string const& name, int pathNr, int depth)
{
    if (shortNames) {
        int varNr = Variables::getGlobalTimeVarNr(pathNr, depth);
        return name + to_string(varNr);
    } else {
        return name + "_" + to_string(pathNr) + "_" + to_string(depth);
    }
}

string Variables::getVar(string const& name, int pathNr, int depth)
{
    if (shortNames) {
        int varNr = Variables::getVarNr(pathNr, depth);
        return name + to_string(varNr);
    } else {
        return name + "_" + to_string(pathNr) + "_" + to_string(depth);
    }
}

string Variables::getVar(string const& name, int pathNr)
{
    if (shortNames) {
        return name + "" + to_string(pathNr);
    } else {
        return name + "_" + to_string(pathNr);
    }
}

