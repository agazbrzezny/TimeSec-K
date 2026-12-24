#include <iomanip>
#include <string>
#include <sstream>
#include <map>
#include <algorithm>
#include <bitset>
#include <ctime>
#include <cstring>
#include <cassert>
#include "efotran.h"
#include "variables.h"
#include "utils.h"
#include "target.h"

using namespace std;

EfoTransl::EfoTransl(const NetTimedModel& model, int k, bool generateModel)
    : k(k), LL(0), model(model), found(0), notfound(0), generateModel(generateModel)
{
}

void EfoTransl::checkEfoFormula(string const& fileName)
{
    const EfoForm* formula = model.getFormula();
    LL = 1;
    Variables::init(LL, k, model.getNrOfComp(), false);
    string fName = fileName + ".smt";
    ofstream of;
    of.open(fName.c_str(), ios::out);
    //of << "(set-logic QF_LIA)\n\n" << endl;
    prepareTransl(of);
    clock_t howLong = clock();
    cerr << "\nCreating " << LL << " symbolic paths of length = " << k << endl;
    cout << "\nCreating " << LL << " symbolic paths of length = " << k << endl;
    createSymbPaths(of);
    cerr << "Translation" << endl << flush;
    of << "; Translated formula" << endl;
    put_assert(of, translate(formula));
    if (Options::initialPath()) {
        // Ustawiamy wymagane ścieżki jako początkowe
        setInitialPaths(of);
    }
    of << "(check-sat)\n";
    if (generateModel) {
        of << "(get-model)\n";
    }
    of.close();
    model.showLCK(LL, k, fileName);
    howLong = clock() - howLong;
#ifdef DEBUG_TRANSL
    cerr << "Time consumed : " << setprecision(4) << double(howLong) / CLOCKS_PER_SEC << endl;
    cerr << endl;
#endif
}

void EfoTransl::prepareTransl(ofstream& of)
{
    initial.resize(static_cast<size_t>(LL));
    initial[0] = true;
    for (int j = 1; j < LL; ++j) initial[static_cast<size_t>(j)] = false;

    of << "(set-logic QF_LIRA)\n\n";

    // Deklaracje zmiennych: declare-const jest krótszy niż declare-fun () Type
    for (int j = 0; j < LL; ++j) {
        for (int m = 0; m <= k; ++m) {
            for (int n = 0; n < model.getNrOfComp(); ++n) {
                of << "(declare-const " << Variables::getVar("w", j, m, n) << " Int)\n";
                of << "(declare-const " << Variables::getVar("a", j, m, n) << " Int)\n";
            }
            for (int n = 0; n < model.getNrOrgClocks(); ++n) {
                of << "(declare-const " << Variables::getVar("x", j, m, n) << " Real)\n";
            }
            of << "(declare-const " << Variables::getVar("t", j, m) << " Real)\n";
        }
    }
    of << '\n';

    // Ograniczenia dziedzinowe dla zmiennych całkowitych (w, a):
    // dolna i górna granica — pomaga solwerowi Z3 w branch-and-bound
    {
        string s;
        s.reserve(4096);
        s = "(assert (and";
        for (int j = 0; j < LL; ++j) {
            for (int m = 0; m <= k; ++m) {
                for (int n = 0; n < model.getNrOfComp(); ++n) {
                    const string wv = Variables::getVar("w", j, m, n);
                    const string av = Variables::getVar("a", j, m, n);
                    const int maxLoc = model.getNrOfLocInComp(n) - 1;
                    const int maxAct = model.getMaxActionInComp(n);
                    s += " (>= "; s += wv; s += " 0)";
                    s += " (<= "; s += wv; s += ' '; s += to_string(maxLoc); s += ')';
                    s += " (>= "; s += av; s += " 0)";
                    s += " (<= "; s += av; s += ' '; s += to_string(maxAct); s += ')';
                }
            }
        }
        s += "))\n";
        of << s;
    }

    // Ograniczenia nieujemności dla zmiennych rzeczywistych (x, t)
    {
        string s;
        s.reserve(2048);
        s = "(assert (and";
        for (int j = 0; j < LL; ++j) {
            for (int m = 0; m <= k; ++m) {
                for (int n = 0; n < model.getNrOrgClocks(); ++n) {
                    s += " (>= "; s += Variables::getVar("x", j, m, n); s += " 0)";
                }
                s += " (>= "; s += Variables::getVar("t", j, m); s += " 0)";
            }
        }
        s += "))\n\n";
        of << s;
    }
}

void EfoTransl::createSymbPaths(ofstream& of)
{
#ifdef DEBUG_TRANSL
    cerr << "createSymbPaths\n";
#endif
    paths.resize(static_cast<size_t>(LL));
    for (int pathNr = 0; pathNr < LL; ++pathNr) {
#ifdef DEBUG_TRANSL
        cerr << "createSymbPaths: pathNr = " << pathNr << "\n";
#endif
        createSymbPath(pathNr, of);
    }
}

void EfoTransl::createSymbPath(int pathNr, ofstream& of)
{
    cout << "createSymbPath\n";
    auto pnr = static_cast<size_t>(pathNr);
    for (int depth = 0; depth <= k; ++depth) {
        paths[pnr].push_back(model.genSymState(pathNr, depth));
    }
    of << "; Path nr " << pathNr << ": first state\n";
    put_assert(of, model.initialState(paths[pnr][0]));
    for (int depth = 0; depth < k; ++depth) {
        auto d = static_cast<size_t>(depth);
        of << "; Path nr " << pathNr << ": transition from " << depth << " to " << depth + 1 << '\n';
        if (depth % 2 == 0) {
            put_assert(of, model.timeSucc(paths[pnr][d], paths[pnr][d + 1]));
        } else {
            put_assert(of, model.actionSucc(paths[pnr][d], paths[pnr][d + 1]));
        }
    }
    // f = f and not paths[pathNr][0].isTimeTrans();
    // of << "; Path nr " << pathNr << ": time transition " << endl;
    // put_assert(of, not paths[pathNr][0].isTimeTrans());
    /*
    for (int j = 0; j < k; ++j) {
        //f = f and (paths[pathNr][j].isTimeTrans() or paths[pathNr][j + 1].isTimeTrans());
        put_assert(of, paths[pathNr][j].isTimeTrans() or paths[pathNr][j + 1].isTimeTrans());
    }
    */
}


void EfoTransl::setInitialPaths(ofstream& of)
{
    of << "; Initial path: 0" << endl;
    put_assert(of, initialPath(0));
    for (int pathNr = 1; pathNr < LL; ++pathNr) {
        if (initial[static_cast<size_t>(pathNr)]) {
            of << "; Initial path: " << pathNr << endl;
            put_assert(of, initialPath(pathNr));
        }
    }
}

void EfoTransl::put_assert(ofstream& of, BoolForm const& form)
{
    of << "(assert " << form.getBf() << ")" << endl << endl;
}

void EfoTransl::put_assert(ofstream& of, string const& s)
{
    of << "(assert " << s << ")" << endl;
}

BoolForm EfoTransl::initialPath(int pathNr)
{
    return model.initialState(paths[static_cast<size_t>(pathNr)][0]);
}

BoolForm EfoTransl::aloop(int pathNr, int j) const
{
    auto pnr = static_cast<size_t>(pathNr);
    return model.fH(paths[pnr][static_cast<size_t>(k)], paths[pnr][static_cast<size_t>(j)]);
}

BoolForm EfoTransl::loopExists(int pathNr) const
{
    BoolForm a(false);
    for (int j = 0; j < k; ++j) {
        a = (a or aloop(pathNr, j));
    }
    return a;
}

BoolForm EfoTransl::fH(int path1, int depth1, int path2, int depth2)
{
    return model.fH(paths[static_cast<size_t>(path1)][static_cast<size_t>(depth1)],
                    paths[static_cast<size_t>(path2)][static_cast<size_t>(depth2)]);
}

BoolForm EfoTransl::translate(const EfoForm* formula)
{
    // int symStatesNumber = LL * (k + 1);
#ifdef DEBUG_TRANSL
    cerr << "Preparing Translation of formula: ";
    cerr << formula.getStr() << endl;
#endif
    // formula.initTranslVect(symStatesNumber);
    // formula.computeNrOfOperators();
#ifdef DEBUG_TRANSL
    cerr << "Number Of Const Nodes = " << formula.getNrOfConstNodes() << endl;
    cerr << "Number Of Variable Nodes = " << formula.getNrOfVarNodes() << endl;
    cerr << "Number Of ConDis Nodes = " << formula.getNrOfConDisNodes() << endl;
    cerr << "Number Of EF Nodes = " << formula.getNrOfEF() << endl;
#endif
    found = notfound = 0;
#ifdef DEBUG_TRANSL
    cerr << "Przed translacją formuły" << endl;
#endif
    Node const* tree = formula->getTree();
    assert(tree != nullptr);
    BoolForm f = transl(tree, 0, 0);
#ifdef DEBUG_TRANSL
    cerr << "NotFound = " << notfound << endl;
    cerr << "Found = " << found << endl;
#endif
    return f;
}

BoolForm EfoTransl::trDis
(Node const* a, Node const* b, int depth, int pathNr)
{
#ifdef DEBUG_TRANSL
    cerr << "In trDis: " << a->getVarNr() << " " << b->getVarNr() << endl;
#endif
    BoolForm f = transl(a, depth, pathNr);
    BoolForm g = transl(b, depth, pathNr);
    return (f or g);
}

BoolForm EfoTransl::trCon
(Node const* a, Node const* b, int depth, int pathNr)
{
#ifdef DEBUG_TRANSL
    cerr << "In trCon\n";
    cerr << " " << a->getSpecLen() << " " << b->getSpecLen() << endl;
#endif
    BoolForm g = transl(a, depth, pathNr) and transl(b, depth, pathNr);
    return g;
}

BoolForm EfoTransl::trNeg(const Node* f, int depth, int pathNr)
{
    // cerr << "Numer zanegowanej zmiennej: " << f->getVarNr() << endl;
    BoolForm g = not model.fP(f->getVarNr(), paths[static_cast<size_t>(pathNr)][static_cast<size_t>(depth)]);
    return g;
}

BoolForm EfoTransl::trEF(Node const* b, int depth, int pathNr)
{
#ifdef DEBUG_TRANSL
    cerr << "EF: translacja na ścieżce nr " << pathNr << ", depth = " << depth << "\n";
#endif
    if (Options::onlyLast()) {
        return transl(b, k, pathNr);
    }
    // Zbieramy wszystkie składniki dysjunkcji i budujemy (or ...) jednym przejściem
    vector<BoolForm> terms;
    terms.reserve(static_cast<size_t>(k - depth + 1));
    for (int j = depth; j <= k; ++j) {
        terms.push_back(transl(b, j, pathNr));
    }
    return Or(terms);
}

BoolForm EfoTransl::transl(Node const* node, int depth, int pathNr)
{
    assert(depth <= k and pathNr <= LL);
    // cerr << "In transl\n";
    // cerr << node << endl;
    BoolForm g;
    ++notfound;
    EfoOper op = node->getOp();
    // cerr << op << endl;
    switch (op) {
        case opFalse: {
            g = BoolForm(false);
            break;
        }
        case opTrue: {
            g = BoolForm(true);
            break;
        }
        case opVar: {
            // cerr << "Numer zmiennej: " << f->getVarNr() << endl;
            g = model.fP(node->getVarNr(), paths[static_cast<size_t>(pathNr)][static_cast<size_t>(depth)]);
            break;
        }
        case opNeg: {
            g = trNeg(node->getLeft(), depth, pathNr);
            break;
        }
        case opDis: {
            g = trDis(node->getLeft(), node->getRight(), depth, pathNr);
            break;
        }
        case opCon: {
            g = trCon(node->getLeft(), node->getRight(), depth, pathNr);
            break;
        }
        case opEF: {
            g = trEF(node->getLeft(), depth, pathNr);
            break;
        }
        default: {
            cout << "Translation Error !\n";
            cerr << "Translation Error !\n";
            exit(1);
        }
    }
#ifdef DEBUG_TRANSL
    // cerr << "Wartość formuły w transl(): ";
    // g.show();
    // cerr << endl;
#endif
    return g;
}

/*
BoolForm EfoTransl::propTr(Node const* f, int depth, int pathNr)
{
    stack< BoolForm> s;
    int n = f->onpSize();
    for (int j = 0; j < n; ++j) {
        OnpNode node = f->getOnpNode(j);
        switch (node.getOp()) {
            case opFalse: {
                s.push(BoolForm(false));
                break;
            }
            case opTrue: {
                s.push(BoolForm(true));
                break;
            }
            case opVar: {
                s.push(model.fP(node.getNr(), paths[pathNr][depth]));
                break;
            }
            case opNeg: {
                s.push(not model.fP(node.getNr(), paths[pathNr][depth]));
                break;
            }
            case opDis: {
                BoolForm b = s.top();
                s.pop();
                BoolForm a = s.top();
                s.pop();
                s.push(a or b);
                break;
            }
            case opCon: {
                BoolForm b = s.top();
                s.pop();
                BoolForm a = s.top();
                s.pop();
                s.push(a and b);
                break;
            }
            default: {
                return BoolForm(false);
            }
        } // switch
    } // for
    assert(s.size() == 1);
    return s.top();
} // transl
*/

void EfoTransl::checkForm(BoolForm const& f)
{
    if (f.isTrue()) {
        cerr << "Formuła ma wartość True" << endl;
    }
    if (f.isFalse()) {
        cerr << "Formuła ma wartość False" << endl;
    }
}

