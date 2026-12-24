#ifndef VARIABLES_H
#define VARIABLES_H

#include <string>

using std::string;

class Variables
{
public:
    static void init(int LL, int k, int nrOfComp, bool shortNames = true);
    static string getVar(string const& name, int pathNr, int depth, int compNr);
    static string getVar(string const& name, int pathNr, int depth);
    static string getGlobalTimeVar(string const& name, int pathNr, int depth);
    static string getVar(string const& name, int pathNr);
private:
    static int getVarNr(int pathNr, int depth, int compNr);
    static int getVarNr(int pathNr, int depth);
    static int getGlobalTimeVarNr(int pathNr, int depth);
private:
    static int LL;
    static int k;
    static int nrOfComp;
    static bool shortNames;
};

#endif
