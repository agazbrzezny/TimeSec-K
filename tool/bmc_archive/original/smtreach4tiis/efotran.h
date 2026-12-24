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
    EfoTransl(const NetTimedModel&, int k, bool generateModel = false);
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
};

#endif
