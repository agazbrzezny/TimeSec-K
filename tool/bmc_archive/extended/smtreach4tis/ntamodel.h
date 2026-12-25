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

#ifndef NTAMODEL_H
#define NTAMODEL_H

#include <iostream>
#include <set>
#include <map>
#include <string>
#include "options.h"
#include "auxtypes.h"
#include "boolform.h"
#include "efoform.h"
#include "globloc.h"
#include "symstate.h"
#include "interval.h"

using std::map, std::ifstream;

class SmplClockCond
{
    friend bool operator<(const SmplClockCond&, const SmplClockCond&);
    friend bool operator==(const SmplClockCond&, const SmplClockCond&);
public:
    SmplClockCond(int x, int y, int cond, int c)
        : x(x), y(y), cond(cond), c(c) {}
    BoolForm toBool(const ClockVal&) const;
private:
    int x, y, cond, c;
};

typedef set< SmplClockCond, less< SmplClockCond > > SetOfSmplClockCond;

class NetTimedModel;

class Vertex
{
    friend class NetTimedModel;
    Vertex() {}
    ~Vertex() {}
    SetOfSmplClockCond invariantSet;
    BoolForm inv(const ClockVal&) const;
};

class Edge
{
    friend class NetTimedModel;
    Edge() {}
    ~Edge() {}
    NumSet clocksToReset;
    SetOfSmplClockCond guardSet;
    BoolForm guard(const ClockVal&) const;
};

class Prox
{
    friend class NetTimedModel;
    friend bool operator<(const Prox&, const Prox&);
    friend bool operator==(const Prox&, const Prox&);
public:
    Prox(Num comp, Num act, Num source, Num target)
        : comp(comp), act(act), source(source), target(target) {}
private:
    int comp, act, source, target;
};

// typedef multiset< Pair, less< Pair > > PairMultiSet;

typedef set< Pair, less< Pair > > PairSet;

typedef set< Trio, less< Trio > > TrioSet;

// <component, vertex>
typedef map< Pair, Vertex*, less< Pair > > VertMap;

// <<component, action>, <source, target>>
// Preserve alternative guards sharing the same component, action, source and target.
typedef std::multimap< Quartet, Edge*, less< Quartet > > EdgeMap;

// <<component, action>, setOfTransitions>
typedef map< Pair, PairSet, less< Pair > > CompActionTransitions;

// <action, setOfComponents>
typedef map< Num, NumSet, less< Num > > ActionComponents;

// <component, setOfNumbers>
typedef map< Num, NumSet, less< Num > > ComponentSetOfNumbers;

class NetTimedModel
{
    friend NetTimedModel product(const NetTimedModel& m1, const NetTimedModel& m2);
public:
    NetTimedModel(int k);
    ~NetTimedModel();
    NetTimedModel(const NetTimedModel&) = delete;
    NetTimedModel& operator=(const NetTimedModel&) = delete;
    SymState genSymState(int pathNr, int depth) const;
    BoolForm fH(const SymState&, const SymState&) const;
    BoolForm fHonlyOrg(const SymState& w1, const SymState& w2) const;
    BoolForm differentLocations(const SymState& w1, const SymState& w2) const;
    // BoolForm fHoneNewReset(const SymState& w1, const SymState& w2, int y) const;
    // BoolForm fHbutOne(const SymState& w1, const SymState& w2, int y) const;
    BoolForm indistinguishable
    (NumVect agent, const SymState& w1, const SymState& w2) const;
    BoolForm distributed
    (NumVectVect agtGroup, const SymState& w1, const SymState& w2) const;
    BoolForm everybody
    (NumVectVect agtGroup, const SymState& w1, const SymState& w2) const;
    BoolForm nonEmptyLocalAction(int j, const SymState& w1, const SymState& w2) const;
    BoolForm emptyLocalAction(int j, const SymState& w1, const SymState& w2) const;
    BoolForm localEvolFunc(int j, const SymState& w1, const SymState& w2) const;
    BoolForm globalEvolFunc(const SymState& w1, const SymState& w2) const;
    BoolForm globalInAllOrNone(const SymState& w) const;
    BoolForm onlyOneAtOnce(const SymState& w) const;
    BoolForm oldActionSucc(const SymState&, const SymState&) const;
    BoolForm actionSucc(const SymState&, const SymState&) const;
    BoolForm newActionSucc(const SymState&, const SymState&) const;
    BoolForm timeSucc(const SymState&, const SymState&) const;
    BoolForm timeActionSucc(const SymState&, const SymState&) const;
    BoolForm fT(const SymState&, const SymState&) const;
    BoolForm fT(const SymState&, const SymState&, int depth) const;
    BoolForm initialState(const SymState& w) const;
    BoolForm properState(const SymState& w) const;
    bool innerInterval(int specVarNr, int k) const;
    BoolForm fP(int varNr, const SymState&) const;
    /*
    int getTotalNrVertBits() const
    {
        return totalNrVertBits;
    }
    int getBitsPerClock() const
    {
        return bitsPerClock;
    }
    */
    const EfoForm* getFormula() const
    {
        return formula;
    }
    void readNetwork(const string& fileName);
    void addLocation(const string&);
    void addTransition(const string&, const string&, const string&);
    void addValuation(const string&, const string&);
    void readIntervals(const string& fileName);
    void readFormula(const string& fileName);
    const std::vector<std::string>& getDistributedGroups() const { return distributedGroups; }
    void setFormula(const string& s)
    {
        delete formula;
        formula = new EfoForm(s);
    }
    size_t vertSize() const
    {
        return vertices.size();
    }
    size_t edgesSize() const
    {
        return edges.size();
    }
    // int getK() const {return k;}
    int getNrOfComp() const
    {
        return  nrOfComp;
    }
    int getNrOrgClocks() const
    {
        return nrOfClocks;
    }
    // Liczba lokacji w komponencie comp (dostępna po readNetwork)
    int getNrOfLocInComp(int comp) const
    {
        return static_cast<int>(compVertices.at(comp).size());
    }
    // Maksymalny numer akcji w komponencie comp (0 = brak akcji, akcje: 1..max)
    int getMaxActionInComp(int comp) const
    {
        return static_cast<int>(maxActionInComponent.at(static_cast<size_t>(comp)));
    }
    void showLCK(int LL, int k, const string& fileName) const;
    void compNrOfBits(int k);
    int getLeftEndPoint(int specVarNr) const;
    int getRightEndPoint(int specVarNr) const;
    bool getInitialPath() const
    {
        return Options::initialPath();
    }
    bool getOnlyLast() const
    {
        return Options::onlyLast();
    }
    bool getActionFirst() const
    {
        return Options::actionFirst();
    }
private:
    std::vector<std::string> distributedGroups;
    bool readAutomaton(ifstream& inFile, string& line);
    void readSharedClocks(const string& line);
    bool readAutomaton(ifstream& inFile);
    void readClocks(const string& line);
    void parseLocation(ifstream& inFile, string& line, int* lineNr);
    void checkClock(int clock);
    void parseTransition(ifstream& inFile, string& line, int* lineNr);
    void parseValuation(ifstream& inFile, string& line, int* lineNr);
    int getClock(const string& str);
    SmplClockCond getSmplClockCond(const string& line);
    BoolForm bef(int comp, int action, const GlobAct& act) const;
    BoolForm bef(int comp, int locNr, const GlobLoc& loc) const;
    void forEachEdge();
    void forEachVert();
    void error(const string& s = "description error") const;
    void buildCaches();
private:
    bool async = false;
    int lineNr = 0;
    bool sharedClocks = false;
    bool diagonal = false;
    // int nrVertices;
    int nrOfComp = 0;
    NumSet localLocations;
    NumSet localClocks;
    NumSetVector clocks;
    int k;
    // int LL;
    int nrOfClocks = 0;
    int clocksMaxVal = 0;
    int nrOfEdges = 0;
    VertMap vertices;  // wierzchołki
    EdgeMap edges; // krawędzie
    ActionComponents actionComponents;      // akcja --> zbiór komponentów
    ComponentSetOfNumbers compActions;      // komponent --> zbiór akcji komponentu
    ComponentSetOfNumbers compClocks;       // komponent --> zbiór zegarów w komponencie
    vector<int> maxActionInComponent;
    CompActionTransitions compActTransitions;
    EfoForm* formula = nullptr;
    vector < Interval > intervals;
    // SetOfShort setOfVars;
    TrioSet val;
    // Precomputed caches built by buildCaches() after reading the network
    map<int, vector<pair<int, Vertex*>>> compVertices;  // component → [(locNr, Vertex*)]
    map<int, vector<Pair>> varToLocs;                   // varNr → [(comp, loc)]
};

#endif

