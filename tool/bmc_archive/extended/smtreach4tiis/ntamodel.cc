/**************************************************************************
 *                                                                        *
 *  This file is a part of BMC4HLTL,                                      *
 *  a program of Bounded Model Checking for HLTL.                         *
 *                                                                        *
 *  Copyright (C) 2020-2026 Agnieszka Zbrzezny <aga.zbrzezny@gmail.com>   *
 *                                                                        *
 *  This program is released under the terms of the license contained     *
 *  in the file LICENSE.                                                  *
 *                                                                        *
 **************************************************************************/

#include <cstdlib>
#include <algorithm>
#include <cctype>
#include <stdexcept>
#include <sstream>
#include <fstream>
#include <cassert>
#include "utils.h"
#include "target.h"
#include "efogrammar.h"
#include "getcopyright.h"
#include "ntamodel.h"

using std::cout, std::cerr, std::endl;
using std::ofstream, std::istringstream;
using std::ios;
using std::to_string;

const int sccEQ = 0;
const int sccLT = 1;
const int sccLE = 2;
const int sccGT = 3;
const int sccGE = 4;

bool operator<(const SmplClockCond& f, const SmplClockCond& g)
{
    return (
               f.x < g.x ||
               (f.x == g.x && f.y < g.y) ||
               (f.x == g.x && f.y == g.y && f.cond < g.cond) ||
               (f.x == g.x && f.y == g.y && f.cond == g.cond && f.c < g.c)
           );
}

bool operator==(const SmplClockCond& f, const SmplClockCond& g)
{
    return (f.x == g.x && f.y == g.y && f.cond == g.cond && f.c == g.c);
}

BoolForm SmplClockCond::toBool(const ClockVal& cv) const
{
    if (cond == sccEQ) {
        if (y == -1) {  // x = c
            return equal(cv[x], c);
        } else {  // x - y = c
            return equal(cv[x], cv[y], c);
        }
    }
    if (cond == sccLT) {
        if (y == -1) {  // x < c
            return lt(cv[x], c);
        } else {  // x - y < c
            return lt(cv[x], cv[y], c);
        }
    }
    if (cond == sccLE) {
        if (y == -1) {  // x <= c
            return le(cv[x], c);
        } else {  // x - y <= c
            return le(cv[x], cv[y], c);
        }
    }
    if (cond == sccGT) {
        if (y == -1) {  // x > c
            return gt(cv[x], c);
        } else {  // x - y > c
            return gt(cv[x], cv[y], c);
        }
    }
    if (cond == sccGE) {
        if (y == -1) {  // x >= c
            return ge(cv[x], c);
        } else {  // x - y >= c
            return ge(cv[x], cv[y], c);
        }
    }
    return BoolForm(false);
}

bool operator<(const Prox& f, const Prox& g)
{
    return
        (f.comp < g.comp ||
         (f.comp == g.comp && f.act < g.act) ||
         (f.comp == g.comp && f.act == g.act && f.source < g.source) ||
         (f.comp == g.comp && f.act == g.act && f.source == g.source && f.target < g.target)
        );
}

bool operator==(const Prox& f, const Prox& g)
{
    return (f.comp == g.comp && f.act == g.act && f.source == g.source && f.target == g.target);
}

BoolForm Edge::guard(const ClockVal& v) const
{
    BoolForm g(true);
    SetOfSmplClockCond::const_iterator si;
    for (si = guardSet.begin(); si != guardSet.end(); ++si) {
        g = g and si->toBool(v);
    }
    return g;
}

BoolForm Vertex::inv(const ClockVal& v) const
{
    BoolForm g(true);
    SetOfSmplClockCond::const_iterator si;
    for (si = invariantSet.begin(); si != invariantSet.end(); ++si) {
        g = g and si->toBool(v);
    }
    return g;
}

NetTimedModel::NetTimedModel(int k) : k(k)
{
    vertices.clear();
    edges.clear();
    val.clear();
}

NetTimedModel::~NetTimedModel()
{
    delete formula;
    for (auto& [key, ptr] : vertices) delete ptr;
    for (auto& [key, ptr] : edges) delete ptr;
}

void NetTimedModel::error(const string& s) const
{
    cerr << lineNr << ": " << s << endl;
    exit(EXIT_FAILURE);
}

void NetTimedModel::readIntervals(string fileName)
{
    lineNr = 0;
    fileName += ".efo";
    const char* fName = fileName.c_str();
    ifstream inFile(fName);
    if (!inFile) {
        cerr << "Cannot open file " << fName << endl;
        exit(1);
    }
    string line;
    if (!readLine(inFile, line, &lineNr)) {
        error("Missing formula");
    }
    cout << line << endl;
    readLine(inFile, line, &lineNr);
    while (line.substr(0, 3) != "end") {
        // cerr << "Przedział: " << line << endl;
        istringstream iss(line);
        string s;
        int left, right;
        iss >> s;
        // cerr << "Lewy: " << s << ":" << s.length() << endl;
        if (s != "[") {
            error("Błędny lewy koniec przedziału");
        }
        iss >> left;
        iss >> right;
        iss >> s;
        // cerr << "left == " << left << " right == " << right << endl;
        assert(left >= 0);
        assert(right == -1 or left <= right);
        if (left > clocksMaxVal) {
            clocksMaxVal = left;
        }
        if (right > clocksMaxVal) {
            clocksMaxVal = right;
        }
        if (s != ")") {
            error("Błędny prawy koniec przedziału");
        }
        intervals.push_back(Interval(left, right));
        readLine(inFile, line, &lineNr);
    }
    // cerr << "Liczba zegarów środowiska: " << intervals.size() << endl;
    // nrNewClocks = intervals.size();
    inFile.close();
}


// TimeSec-K / BMC4TimeSec compatibility extension.
// E and D over nonempty subsets of A,B,I,S, singleton C. Multiagent C is
// evaluated by the separate complete finite-quotient checker. For D the
// translator must verify G is exactly the union projection of the members.
// The operand must be a Boolean proposition: nested epistemic operators
// are already rejected by validateKFragment in efotran.cc.
static std::string expandTimedGroupKnowledge(std::string text, std::vector<std::string>& distributedGroups)
{
    // Expand innermost group occurrence first so the legacy EF parser
    // receives only K[agent] and ordinary Boolean operators.
    for (int guard = 0; guard < 32; ++guard) {
        std::size_t opPos = std::string::npos;
        char kind = 0;
        for (std::size_t i = 0; i + 2 < text.size(); ++i) {
            if ((text[i] == 'E' || text[i] == 'D' || text[i] == 'C') &&
                text[i+1] == '[' && (i == 0 || !std::isalnum(static_cast<unsigned char>(text[i-1])))) {
                opPos = i; kind = text[i]; break;
            }
        }
        if (opPos == std::string::npos) return text;
        std::size_t endGroup = text.find(']',opPos+2);
        if (endGroup == std::string::npos || endGroup+1 >= text.size() || text[endGroup+1] != '(')
            throw std::runtime_error("Malformed E/D/C group syntax; expected E[A,B](phi)");
        std::string members = text.substr(opPos+2,endGroup-(opPos+2));
        members.erase(std::remove_if(members.begin(),members.end(),[](unsigned char c){return std::isspace(c);}),members.end());
        std::string agents;
        if (members.empty() || members.size()%2==0)
            throw std::runtime_error("Expected a nonempty comma-separated group of A,B,I,S");
        for (std::size_t j=0;j<members.size();++j) {
            char a=members[j];
            if (j%2) { if(a!=',') throw std::runtime_error("Expected comma in group"); }
            else { if ((a!='A'&&a!='B'&&a!='I'&&a!='S') || agents.find(a)!=std::string::npos)
                       throw std::runtime_error("Invalid or repeated group member");
                   agents+=a; }
        }
        std::sort(agents.begin(),agents.end());
        const bool singleton = agents.size()==1;
        std::size_t startOperand=endGroup+2, close=std::string::npos;
        int depth=1;
        for (std::size_t i=startOperand;i<text.size();++i) {
            if (text[i]=='(') ++depth;
            else if (text[i]==')' && --depth==0) {close=i;break;}
        }
        if (close == std::string::npos) throw std::runtime_error("Missing closing group-knowledge parenthesis");
        std::string phi=text.substr(startOperand,close-startOperand);
        if (phi.empty()) throw std::runtime_error("Empty operand for E/D/C");
        std::string repl;
        if (kind=='C' && !singleton)
            throw std::runtime_error("Multiagent C requires the complete finite quotient checker, not a local SMT expansion");
        if (singleton) repl="K["+agents+"]("+phi+")";
        else if (kind=='D') { distributedGroups.push_back(agents); repl="K[G]("+phi+")"; }
        else {
            repl="(";
            for (std::size_t j=0;j<agents.size();++j) {
                if(j) repl+=" & ";
                repl+="K["+std::string(1,agents[j])+"]("+phi+")";
            }
            repl+=")";
        }
        text.replace(opPos,close+1-opPos,repl);
    }
    throw std::runtime_error("Group-knowledge expansion exceeded safety limit");
}

void NetTimedModel::readFormula(string fileName)
{
    lineNr = 0;
#ifdef DEBUG_NETMODEL
    cout << "Reading formula\n";
#endif
    fileName += ".efo";
    const char* fName = fileName.c_str();
    ifstream inFile(fName);
    if (!inFile) {
        cerr << "Cannot open file " << fName << endl;
        exit(1);
    }
    string line;
    if (!readLine(inFile, line, &lineNr)) {
        error("Missing formula");
    }
    cout << line << endl;
    if (line.find("EF_") != string::npos && line.find("K[") != string::npos) {
        error("EF_ interval syntax with K is unsupported in bounded epistemic fragment");
    }
    distributedGroups.clear();
    line = expandTimedGroupKnowledge(line, distributedGroups);
    string onp = efo2onp(line);
    if (onp == "") {
        error("Error in formula");
    }
    cout << onp << endl;
    setFormula(onp);
    // cerr << "Przeczytana i rozpoznana formuła zdaniowa\n";
    inFile.close();
}

void NetTimedModel::readNetwork(string fileName)
{
    fileName += ".nta";
    const char* fName = fileName.c_str();
    ifstream inFile(fName);
    if (!inFile) {
        cerr << "Cannot open file " << fName << endl;
        exit(1);
    }
    // A joint-event label can represent multiple original actions.  It must
    // never be interpreted as a single original TIIS action.
    string markerLine;
    while (std::getline(inFile, markerLine)) {
        if (markerLine == "# TIMESEC_K_JOINT_ACTIONS_TIS_ONLY") {
            cerr << "Joint-event compilation requires TIS/SSTIS; not valid as an interleaved model." << endl;
            exit(3);
        }
        if (markerLine.rfind("clocks ", 0) == 0) break;
    }
    inFile.clear();
    inFile.seekg(0);
    lineNr = 0;
    string line;
    readLine(inFile, line, &lineNr);
    if (line.substr(0, 7) != "network") {
        error("Expected network");
    }
    // vector< string > mcr = getCopyRight();
    // cout << mcr[0] << endl << mcr[1] << endl << endl;
    readLine(inFile, line, &lineNr);
    // cerr << line << endl;
    if (line.substr(0, 7) == "clocks ") {
        sharedClocks = true;
        istringstream iss(line);
        string s;
        iss >> s;
        iss >> nrOfClocks;
    }
    bool koniec;
    do {
        koniec = readAutomaton(inFile, line);
    } while (koniec);
    if (diagonal) {
        cerr << "Network of Diagonal Timed Automata\n";
    } else {
        cerr << "Network of Diagonal Free Timed Automata\n";
    }
    inFile.close();
    buildCaches();
}

void NetTimedModel::buildCaches()
{
    for (auto& [key, ptr] : vertices) {
        compVertices[key.first].emplace_back(key.second, ptr);
    }
    for (const auto& trio : val) {
        varToLocs[trio.second].emplace_back(trio.first);
    }
}

bool NetTimedModel::readAutomaton(ifstream& inFile, string &line)
{
    compClocks[nrOfComp].insert(0);
    compClocks[nrOfComp].clear();
    if (sharedClocks) {
        for (int j = 0; j < nrOfClocks; ++j) {
            compClocks[nrOfComp].insert(j);
        }
    }
    // cerr << line << endl;
    localLocations.clear();
    // string line;
    if (nrOfComp > 0 or sharedClocks) {
        readLine(inFile, line, &lineNr);
    }
    if (line.substr(0, 3) == "end") {
        return false;
    }
    if (line.substr(0, 9) != "automaton") {
        error("Keyword \"automaton\" expected");
    }
    // Allow passive observer components with no outgoing transition.
    compActions[nrOfComp];
    if (maxActionInComponent.size() <= static_cast<size_t>(nrOfComp))
        maxActionInComponent.resize(static_cast<size_t>(nrOfComp+1), 0);
    readLine(inFile, line, &lineNr);
    // wczytywanie numerow zegarow
    if (line.substr(0, 6) == "clocks") {
        if (not sharedClocks) {
            readSharedClocks(line);
            readLine(inFile, line, &lineNr);
        } else {
            error("Clocks were defined globally");
        }
    }
#ifdef DEBUG_NETMODEL
    cout << "Reading automaton\n";
#endif
    cout << "wczytywanie lokacji i tranzycji\n";
    while (line.substr(0, 9) != "valuation") {
        if (line.substr(0, 9) == "location ") {
            parseLocation(inFile, line, &lineNr);
        } else if (line.substr(0, 11)  == "transition ") {
            parseTransition(inFile, line, &lineNr);
        } else {
            error("Location or Transition expected");
        }
    }
    parseValuation(inFile, line, &lineNr);
    //readLine(inFile, line); // formula
    //readLine(inFile, line);
    //formula = new EctlForm(line);
    readLine(inFile, line, &lineNr);
    while (line.substr(0, 3) != "end") {
        readLine(inFile, line, &lineNr);
    }
    // cerr << "Ilość wczytanych krawędzi : " << nrOfEdges << endl;
    // cerr << "Ilość krawędzi : " << edges.size() << endl;
    if (not consecutive<>(localLocations)) {
        cerr << "Local locations: ";
        for (auto elem : localLocations) {
            cerr << "x" << elem << " ";
        }
        cerr << endl;
        error("The set of locations' numbers is not consecutive");
    }
    //
    showSet(compClocks.at(nrOfComp), to_string(nrOfComp));
    ++nrOfComp;
    return true;
} // readAutomaton

/*
void NetTimedModel::readClocks(const string& line)
{
    localClocks.clear();
    istringstream iss(line);
    string str;
    iss >> str;
    int clockNr;
    while (iss >> str) {
        if (str.length() > 0 and str[0] == 'x') {
            str = str.substr(1, str.length() - 1);
        }
        try {
            clockNr = stoi(str);
        } catch(...) {
            error("Bad clock format");
        }
        if (clockNr == nrOfClocks) {
            ++nrOfClocks;
        } else {
            error("Bad clock number: " + to_string(clockNr) + " Expected: " + to_string(nrOfClocks));
        }
        localClocks.insert(clockNr);
    }
    if (not consecutive<>(localClocks)) {
        cerr << "Local clocks: ";
        for (auto elem: localClocks) {
            cerr << "x" << elem << " ";
        }
        cerr << endl;
        error("The set of clocks' numbers is not consecutive");
    }
    // clocks.insert(localClocks.begin(), localClocks.end());
    clocks.push_back(localClocks);
}
*/

void NetTimedModel::readSharedClocks(const string& line)
{
    localClocks.clear();
    istringstream iss(line);
    string str;
    iss >> str;
    int clockNr;
    while (iss >> str) {
        if (str.length() > 0 and str[0] == 'x') {
            str = str.substr(1, str.length() - 1);
        }
        try {
            clockNr = stoi(str);
        } catch (...) {
            error("Bad clock format");
        }
        if (clockNr == nrOfClocks) {
            ++nrOfClocks;
        } else {
            error("Bad clock number: " + to_string(clockNr) + " Expected: " + to_string(nrOfClocks));
        }
        compClocks[nrOfComp].insert(clockNr);
        localClocks.insert(clockNr);
    }  
               
    if (not consecutive<>(localClocks)) {
        cerr << "Local clocks: ";
        for (auto elem : localClocks) {
            cerr << "x" << elem << " ";
        }
        cerr << endl;
        error("The set of clocks' numbers is not consecutive");
    }
    // clocks.insert(localClocks.begin(), localClocks.end());
    clocks.push_back(localClocks);
}

void NetTimedModel::parseLocation(ifstream& inFile, string& line, int* lineNr)
{
    istringstream iss(line);
    string s;
    iss >> s;
    int nr;
    iss >> nr;
    if (!iss) {
        error("Błędna lokacja");
    }
    if (localLocations.find(nr) != localLocations.end()) {
        error("Location " + to_string(nr) + " already defined");
    } else {
        localLocations.insert(nr);
    }
    if (nr < 0) {
        error("Location number should be nonnegative");
    }
    Vertex *w = new Vertex();
    vertices[Pair(nrOfComp, nr)] = w;
    readLine(inFile, line, lineNr);
    while (line.substr(0, 3) != "end") {
        w->invariantSet.insert(getSmplClockCond(line));
        readLine(inFile, line, lineNr);
    }
    readLine(inFile, line, lineNr);
} // parseLocation

void NetTimedModel::parseTransition(ifstream& inFile, string& line, int* lineNr)
{
    ++nrOfEdges;
    istringstream iss(line);
    string s;
    iss >> s;
    int w1, w2, action = 0;
    iss >> w1;
    if (!iss) {
        error("Błędna lokacja źródłowa");
    }
    if (localLocations.find(w1) == localLocations.end()) {
        error("Location " + to_string(w1) + " is not defined");
    }
    iss >> w2;
    if (!iss) {
        error("Błędna lokacja docelowa");
    }
    if (localLocations.find(w2) == localLocations.end()) {
        error("Location " + to_string(w2) + " is not defined");
    }
    iss >> action;
    if (!iss) {
        error("Błędna akcja");
    }
    if (action <= 0) {
        error("Action number should be greater than zero");
    }
    iss >> s;
    Edge *e = new Edge();
    if (maxActionInComponent.size() == (size_t) nrOfComp) {
        maxActionInComponent.push_back(0);
    }
    assert(maxActionInComponent.size() == (size_t)(nrOfComp + 1));
    if (action > maxActionInComponent[static_cast<size_t>(nrOfComp)]) {
        maxActionInComponent[static_cast<size_t>(nrOfComp)] = action;
    }
    compActions[nrOfComp].insert(action);
    actionComponents[action].insert(nrOfComp);
    const Quartet edgeKey(Pair(nrOfComp, action), Pair(w1, w2));
    edges.emplace(edgeKey, e);
    compActTransitions[Pair(nrOfComp, action)].insert(Pair(w1, w2));
    bool isGuard;
    do {
        readLine(inFile, line, lineNr);
        isGuard = line.substr(0, 5) != "reset";
        isGuard = isGuard and (line.substr(0, 3) != "end");
        if (isGuard) {
            e->guardSet.insert(getSmplClockCond(line));
        }
    } while (isGuard);
    // cerr << "Sekcja reset: " << line << endl;
    if (line.substr(0, 6) == "reset ") {
        line = line.substr(6, line.length() - 6);
        // cerr << "Zegary: " << line << endl;
        istringstream iss(line);
        // string s;
        // iss >> s;
        string xs;
        // cerr << "In parseTransition(): Zegary do wyzerowania: ";
        while (iss >> xs) {
            if (!isdigit(xs[0])) {
                xs = xs.substr(1, xs.length() - 1);
            }
            // cerr << xs << " ";
            // int x = atoi(xs.c_str());
            int x = stoi(xs);
            if (x < nrOfClocks) {
                e->clocksToReset.insert(x);
                // compClocks[nrOfComp].insert(x);
            } else {
                error("Incorrect clock");
            }
        }
        readLine(inFile, line, lineNr);
    } // reset
    // warunek na zmienne oraz instrukcje
    if (line.substr(0, 3) != "end") {
        error("Expected end");
    }
    // The global reset encoding identifies a transition by this tuple.
    // Distinct guards are legal alternatives only with the same reset set.
    // Reject ambiguous reset choices instead of silently merging them.
    const auto alternatives = edges.equal_range(edgeKey);
    for (auto it = alternatives.first; it != alternatives.second; ++it) {
        if (it->second->clocksToReset != e->clocksToReset) {
            error("Parallel transitions with the same key have different reset sets; use distinct action labels");
        }
    }
    readLine(inFile, line, lineNr);
} // parseTransition

void NetTimedModel::checkClock(int clock)
{
    if (sharedClocks) {
        if (clock < 0) {
            error("Clock number has to be nonnegative");
        }
        if (clock >= nrOfClocks) {
            error("Clock number has to be less than " + to_string(nrOfClocks));
        }
    } else {
        if (localClocks.find(clock) == localClocks.end()) {
            error("Clock x" + to_string(clock) + " was not declared");
        }
    }
}

SmplClockCond NetTimedModel::getSmplClockCond(const string& line)
{
    istringstream iss(line);
    string str;
    iss >> str;
    int x = getClock(str);
    checkClock(x);
    // compClocks[nrOfComp].insert(x);
    int y = -1;
    iss >> str;
    if (str == "-") {
        diagonal = true;
        iss >> str;
        y = getClock(str);
        checkClock(y);
        // compClocks[nrOfComp].insert(y);
        iss >> str;
    }
    int cond = 0;
    if (str == "=") {
        cond = sccEQ;
    } else if (str == "<") {
        cond = sccLT;
    } else if (str == "<=") {
        cond = sccLE;
    } else if (str == ">") {
        cond = sccGT;
    } else if (str == ">=") {
        cond = sccGE;
    } else {
        error("Incorrect relation symbol");
    }
    iss >> str;
    if (not isInteger(str)) {
        error("The constant in clock condition has to be a natural number");
    }
    int c = stoi(str);
    if (c > clocksMaxVal) {
        clocksMaxVal = c;
    }
    return SmplClockCond(x, y, cond, c);
}

int NetTimedModel::getClock(string str)
{
    if (str.length() == 0) {
        error("Incorrect clock format");
    }
    if (str[0] != 'x') {
        error("Incorrect clock format");
    }
    str = str.substr(1, str.length() - 1);
    if (not isInteger(str)) {
        error("Incorrect clock format");
    }
    return stoi(str);
}

void NetTimedModel::parseValuation(ifstream& inFile, string& line, int* lineNr)
{
#ifdef DEBUG_NETMODEL
    cout << "Reading valuation\n";
#endif
    readLine(inFile, line, lineNr);
    while (line.substr(0, 3) != "end") {
        istringstream iss(line);
        int location, varNr;
        iss >> location;
        if (!iss) {
            error("Błędna lokacja");
        }
        if (localLocations.find(location) == localLocations.end()) {
            error("Location " + to_string(location) + " is not defined");
        }
        while (iss >> varNr) {
            val.insert(Trio(Pair(nrOfComp, location), varNr));
        }
        readLine(inFile, line, lineNr);
    }
}

SymState NetTimedModel::genSymState(int pathNr, int depth) const
{
#ifdef DEBUG_NETMODEL
    cerr << "pathNr == " << pathNr << ", depth == " << depth << endl;
#endif
    SymState w(nrOfComp, nrOfClocks, pathNr, depth);
    return w;
}

BoolForm NetTimedModel::bef(int comp, int action, const GlobAct& globalAction) const
{
    return globalAction[comp].equal(action);
}

BoolForm NetTimedModel::bef(int comp, int locNr, const GlobLoc& globalLocation) const
{
    return globalLocation[comp].equal(locNr);
}

BoolForm NetTimedModel::nonEmptyLocalAction(int j, const SymState& w1, const SymState& w2) const
// j - numer komponentu
{
    BoolForm f(false);
    auto actions = compActions.find(j)->second;
    // showSet(actions, "actions in component nr " + to_string(j));
    for (int action : actions) {
        // cout << "action: " << action << ", component: " << j << endl;
        auto transitions = compActTransitions.find(Pair(j, action));
        assert(transitions != compActTransitions.end());
        BoolForm g(false);
        for (auto trans : transitions->second) {
            int source = trans.first;
            int target = trans.second;
            // The source/target pair can have several alternative clock guards.
            const auto alternatives = edges.equal_range(Quartet(Pair(j, action), Pair(source, target)));
            assert(alternatives.first != alternatives.second);
            for (auto emi = alternatives.first; emi != alternatives.second; ++emi) {
                // zmiana lokacji
                BoolForm e = w1.globLoc.bef(j, source) and w2.globLoc.bef(j, target);
                // warunek umożliwienia tranzycji
                e = e and emi->second->guard(w1.cv);
                // inwariant po wykonaniu tranzycji
                e = e and vertices.find(Pair(j, target))->second->inv(w2.cv);
                // zegary do wyzerowania
                // cout << "NonEmpty: Component nr " << j << endl;
                if (!sharedClocks && compClocks.count(j) > 0) {
                    auto clocksToUnchange = compClocks.at(j);
                    for (int c : emi->second->clocksToReset) {
                        // cerr << "Kolejny zegar do wyzerowania: " << c << endl;
                        clocksToUnchange.erase(c);
                    }
                    e = e and unchange(w1.cv, w2.cv, clocksToUnchange);
                }
                if (!sharedClocks)
                    e = e and reset(w1.cv, w2.cv, emi->second->clocksToReset);
                g = g or e;
            }
        }
        // do wykonania akcja action
        // cerr << "Kodowana akcja " << action << " w komponencie nr " << j << endl;
        g = g and bef(j, action, w2.globAct);
        f = f or g;
    }
    return f;
}

BoolForm NetTimedModel::emptyLocalAction(int j, const SymState& w1, const SymState& w2) const
// j - numer komponentu
{
    // cout << "Empty: Component nr " << j << endl;
    BoolForm f = equal(w1.globLoc[j], w2.globLoc[j]) and w2.globAct[j].emptyAction();
    // zegary do pozostawienia bez zmian
    if (!sharedClocks && compClocks.count(j) > 0) {
        auto clocksToUnchange = compClocks.at(j);
        f = f and unchange(w1.cv, w2.cv, clocksToUnchange);
    }
    return f;
}

BoolForm NetTimedModel::localEvolFunc(int j, const SymState& w1, const SymState& w2) const
// j - numer komponentu
{
    BoolForm f = nonEmptyLocalAction(j, w1, w2);
    BoolForm g = emptyLocalAction(j, w1, w2);
    return f or g;
}

BoolForm NetTimedModel::globalEvolFunc(const SymState& w1, const SymState& w2) const
{
    BoolForm g(true);
    for (int j = 0; j < nrOfComp; ++j) {
        g = g and localEvolFunc(j, w1, w2);
    }
    // Shared-clock semantics: reset is GLOBAL across a synchronized joint step.
    // A passive component must not freeze a clock reset by another component.
    // Select reset transitions using both the action and their source/target
    // locations; unreset clocks have one global frame condition.
    if (sharedClocks) {
        for (int c = 0; c < nrOfClocks; ++c) {
            BoolForm mustReset(false);
            for (const auto& [transition, edge] : edges) {
                if (edge->clocksToReset.count(c) == 0) continue;
                const int comp = transition.first.first;
                const int act = transition.first.second;
                const int src = transition.second.first;
                const int dst = transition.second.second;
                const BoolForm selected = bef(comp, act, w2.globAct)
                    and bef(comp, src, w1.globLoc)
                    and bef(comp, dst, w2.globLoc)
                    and edge->guard(w1.cv);
                mustReset = mustReset or selected;
            }
            g = g and Imp(mustReset, w2.cv[c].zero());
            g = g and Imp(not mustReset, equal(w1.cv[c], w2.cv[c]));
        }
    }
    // Disable null joint action
    BoolForm h(false);
    for (int j = 0; j < nrOfComp; ++j) {
        h = h or (w2.globAct[j].nonEmptyAction());
    }
    return (g and h);
}

BoolForm NetTimedModel::globalInAllOrNone(const SymState& w) const
{
    BoolForm h(true);
    for (auto elem : actionComponents) {
        int action = elem.first;
        NumSet components;
        for (int comp : elem.second) {
            components.insert(comp);
        }
        assert(components.size() > 0);
        if (components.size() > 1) {
            BoolForm h1(true);
            BoolForm h2(true);
            for (int j : components) {
                BoolForm g = bef(j, action, w.globAct);
                h1 = h1 and g;
                h2 = h2 and not g;
            }
            h = h and (h1 or h2);
        }
    }
    return h;
}

BoolForm NetTimedModel::onlyOneAtOnce(const SymState& w) const
{
    BoolForm h(false);
    for (auto it = actionComponents.begin(); it != actionComponents.end(); ++it) {
        int action = it->first;
        NumSet noChange;
        for (int nr = 0; nr < nrOfComp; ++nr) {
            noChange.insert(nr);
        }
        NumSet change;
        for (int comp : it->second) {
            change.insert(comp);
            noChange.erase(comp);
        }
        assert(change.size() > 0);
        assert(change.size() + noChange.size() == (size_t) nrOfComp);
        BoolForm a(true);
        for (Num j : change) {
            a = a and bef(j, action, w.globAct);
        }
        for (Num j : noChange) {
            a = a and w.globAct[j].emptyAction();
        }
        h = h or a;
    }
    return h;
}

BoolForm NetTimedModel::actionSucc(const SymState& w1, const SymState& w2) const
{
    BoolForm a = globalEvolFunc(w1, w2);
    if (async) {
        a = a and onlyOneAtOnce(w2);
    } else {
        a = a and globalInAllOrNone(w2);
    }
    return a;
}

BoolForm NetTimedModel::timeSucc(const SymState& w1, const SymState& w2) const
{
    BoolForm a(equal(w1.globLoc, w2.globLoc));
    for (int j = 0; j < nrOfComp; ++j) {
        a = a and w2.globAct[j].emptyAction();
    }
    BoolForm t = timePassage(w1.cv, w2.cv, w2.delta);
    BoolForm c(true);
    for (int j = 0; j < nrOfComp; ++j) {
        BoolForm g(false);
        for (const auto& [locNr, vertex] : compVertices.at(j)) {
            BoolForm h(equal(w2.globLoc[j], locNr));
            h = h and vertex->inv(w2.cv);
            g = g or h;
        }
        c = c and g;
    }
    return (a and t and c);
    // return (not w1.cv.isFinal(clocksMaxVal) and a and c);
}

BoolForm NetTimedModel::fT(const SymState& w1, const SymState& w2) const
{
    BoolForm ts = w2.isTimeTrans() and timeSucc(w1, w2);
    // ts.show();
    BoolForm as = w2.isActionTrans() and actionSucc(w1, w2);
    // as.show();
    return (ts or as);
}

BoolForm NetTimedModel::fT(const SymState& w1, const SymState& w2, int depth) const
{
    BoolForm tas(false);
    if (depth % 2 == 0) {
        // cerr << "Time transition: " << depth << endl;
        tas = w2.isTimeTrans() and timeSucc(w1, w2);
    } else {
        // cerr << "Action transition: " << depth << endl;
        tas = (w2.isActionTrans()) and actionSucc(w1, w2);
    }
    return tas;
}

BoolForm NetTimedModel::initialState(const SymState& w) const
{
    BoolForm f(true);
    for (int j = 0; j < nrOfComp; ++j) {
        f = f and bef(j, 0, w.globLoc);
    }
    f = f and w.cv.allZero();
    f = f and w.delta.zero();
    // f = f and w.cv.allOne() and w.av.allOne();
    return f;
}

BoolForm NetTimedModel::properState(const SymState&) const
{
    BoolForm f(true);
    /*
    if (nrOfClocks > 0) {
        if (diagonal) {
            f = f and w.v.allProper(nrOfClocks * (clocksMaxVal + 1));
        } else {
            f = f and w.v.allProper(clocksMaxVal + 1);
        }
    }
    */
    return f;
}

bool NetTimedModel::innerInterval(int specVarNr, int k) const
{
    return (intervals[static_cast<size_t>(specVarNr)].getRight() <= k);
}

BoolForm NetTimedModel::fP(int varNr, const SymState& w) const
{
    BoolForm a(false);
    auto it = varToLocs.find(varNr);
    if (it == varToLocs.end()) return a;
    for (const auto& [comp, loc] : it->second) {
        a = a or bef(comp, loc, w.globLoc);
    }
    return a;
}

int NetTimedModel::getLeftEndPoint(int specVarNr) const
{
    return intervals[static_cast<size_t>(specVarNr)].getLeft();
}

int NetTimedModel::getRightEndPoint(int specVarNr) const
{
    return intervals[static_cast<size_t>(specVarNr)].getRight();
}

BoolForm NetTimedModel::fH(const SymState& w1, const SymState& w2) const
{
    return equal(w1.globLoc, w2.globLoc) and equivalent(w1.cv, w2.cv, clocksMaxVal);
}

BoolForm NetTimedModel::fHonlyOrg(const SymState& w1, const SymState& w2) const
{
    return equal(w1.globLoc, w2.globLoc) and equivalent(w1.cv, w2.cv, clocksMaxVal);
}

void NetTimedModel::forEachEdge() {}
void NetTimedModel::forEachVert() {}

void NetTimedModel::showLCK(int LL, int k, string fileName) const
{
    fileName += ".lck";
    const char* fName = fileName.c_str();
    ofstream f;
    f.open(fName, ios::out);
    f << "# Number of components\n";
    f << nrOfComp << "\n";
    f << "# LL k\n";
    f << LL << " " << k << endl;
    f << "# Number of clocks\n";
    f << nrOfClocks << endl;
    f << "# clocksMaxVal\n";
    f << clocksMaxVal << endl;
    f.close();
}

