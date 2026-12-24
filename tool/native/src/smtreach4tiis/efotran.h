#ifndef ECTLTRAN_H
#define ECTLTRAN_H

#include <iostream>
#include <set>
#include <map>
#include <stack>
#include <string>
#include <fstream>
#include "auxtypes.h"
#include "efogrammar.h"
#include "efoform.h"
#include "boolform.h"
#include "ntamodel.h"
#include "arithexp.h"

using std::ofstream;

class EfoTransl {
public:
    // generateModel: czy emitować (get-model) po (check-sat); domyślnie false
    EfoTransl(const NetTimedModel&, int k, bool generateModel = false, bool timedKnowledge = false, const string& agentMapFile = "", const string& ageQuantum = "", bool alignedHistory = false, bool localRecall = false);
    ~EfoTransl() = default;
    void checkEfoFormula(string const& fileName);
private:
    void prepareTransl(ofstream&);
    void createSymbPaths(ofstream&);
    void createSymbPath(int pathNr, ofstream&);
    void setInitialPaths(ofstream&);
    void put_assert(ofstream&, BoolForm const&);
    void put_assert(ofstream&, string const&);
    string getVariable(string const& name, int pathNr, int depth, size_t compNr);
    BoolForm initialPath(int pathNr);
    BoolForm fH(int depth1, int pathNr1, int depth2, int pathNr2);
    BoolForm aloop(int depth, int pathNr) const;
    BoolForm loopExists(int pathNr) const;
    ArithExp totalPrice(int pathNr, size_t left, size_t right);
    BoolForm priceLessThanRight(ArithExp td, size_t rightEndPoint);
    BoolForm priceInInterval(ArithExp td, size_t leftEndPoint, size_t rightEndPoint);
    BoolForm translate(const EfoForm*);
    int getNextFreePathNr();
    BoolForm trDis(Node const*, Node const*, int depth, int pathNr);
    BoolForm trCon(Node const*, Node const*, int depth, int pathNr);
    BoolForm trNeg(const Node* a, int depth, int pathNr);
    BoolForm trEF(Node const* b, int depth, int pathNr);
    BoolForm transl(Node const* f, int depth, int pathNr);
    BoolForm propTr(Node const* f, int depth, int pathNr);
    void translation(Node* node);
    void checkForm(BoolForm const& f);
    bool hasK(const Node* node) const;
    int maximumCommonDepth(const Node* node) const;
    BoolForm commonUnfold(const Node* proposition, int rounds, int sourcePath, int sourceDepth);
    BoolForm boundedCommon(const Node* proposition, int rounds, int depth);
    string prefixAt(int pathNr, int depth) const;
    string bindersAt(int pathNr, int depth) const;
    string domainsAt(int pathNr, int depth) const;
    void validateKFragment(const Node* node, bool insideK = false) const;
    BoolForm boundedKnowledge(const Node* proposition, int observer, int depth);
    BoolForm boundedPossibility(const Node* proposition, int observer, int depth);
    BoolForm epistemicObservation(int observer, int depth) const;
    string namedAgentObservation(int observer, int mainDepth, int altDepth) const;
    string namedAgentObservationAt(int observer, int path0, int depth0, int path1, int depth1) const;
    string namedAgentLocalRecall(int observer, int mainDepth, int altDepth) const;
    string namedAgentAlignedHistory(int observer, int depth) const;
    string elapsedTime(int pathNr, int depth) const;
    void readAgentMap(const string& agentMapFile);

    string alternatePrefix(int depth) const;
    string alternateBinders(int depth) const;
    string alternateDomains(int depth) const;
    static string smtAnd(const vector<string>& parts);


private:
    int k; // dlugosc sciezki
    int LL; // ilosc sciezek
    const NetTimedModel& model;
    // vector<BoolForm> vec;
    vector< vector<SymState> > paths;
    vector< bool > initial;
    int found;        // ile znalezionych
    int notfound;     // ile nieznalezionych
    bool generateModel; // czy emitować (get-model)
    bool timedKnowledge;
    string ageQuantumSmt; // empty => exact ages as in v48; otherwise positive rational SMT term
    bool alignedHistory; // v53: prefix-indexed local observations, equal depths only
    bool localRecall; // v54: finite stutter-reduced local observations, variable depths
    bool useKnowledge = false;
    std::map<int, std::vector<int>> agentComponents;
    // Agent-local one-shot event monitor -> fresh reset clock pairs (v48).
    std::map<int, std::vector<std::pair<int,int>>> agentEventAges;

};

#endif
