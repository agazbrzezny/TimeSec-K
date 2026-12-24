#include <iomanip>
#include <string>
#include <sstream>
#include <map>
#include <algorithm>
#include <bitset>
#include <ctime>
#include <cstring>
#include <cassert>
#include <stdexcept>
#include <set>
#include <cctype>
#include "efotran.h"
#include "variables.h"
#include "utils.h"
#include "target.h"

using namespace std;

// V50: parse an exact *positive rational*, never a binary floating-point value.
// Returning an SMT Real term avoids rounding at guard and observation boundaries.
static string positiveAgeQuantumSmt(const string& raw)
{
    if (raw.empty()) return ""; // Backward-compatible V48 exact equality.
    const auto slash = raw.find('/');
    if (slash != string::npos && raw.find('/',slash+1) != string::npos)
        throw std::runtime_error("Bad --k-age-quantum (expected positive N or N/D): " + raw);
    const string n = slash == string::npos ? raw : raw.substr(0,slash);
    const string d = slash == string::npos ? "1" : raw.substr(slash+1);
    auto positiveInt = [&](const string& x) -> long long {
        if (x.empty() || !std::all_of(x.begin(),x.end(),[](unsigned char c){return std::isdigit(c);}))
            throw std::runtime_error("Bad --k-age-quantum (expected positive N or N/D): " + raw);
        long long value = 0;
        try { value = std::stoll(x); }
        catch (...) { throw std::runtime_error("--k-age-quantum outside integer range: " + raw); }
        if (value <= 0 || value > 1000000)
            throw std::runtime_error("--k-age-quantum numerator and denominator must be in 1..1000000: " + raw);
        return value;
    };
    const long long nn=positiveInt(n), dd=positiveInt(d);
    return "(/ " + std::to_string(nn) + ".0 " + std::to_string(dd) + ".0)";
}


EfoTransl::EfoTransl(const NetTimedModel& model, int k, bool generateModel, bool timedKnowledge, const string& agentMapFile, const string& ageQuantum, bool alignedHistory, bool localRecall)
    : k(k), LL(0), model(model), found(0), notfound(0), generateModel(generateModel), timedKnowledge(timedKnowledge), ageQuantumSmt(positiveAgeQuantumSmt(ageQuantum)), alignedHistory(alignedHistory), localRecall(localRecall)
{
    readAgentMap(agentMapFile);
    // D_G is K on the exact union projection, not on an arbitrary caller's G.
    // This local-map equality is required even for standalone CLI use.
    for (const auto& group : model.getDistributedGroups()) {
        if (localRecall || alignedHistory)
            throw std::runtime_error("Distributed group expansion is validated only for endpoint observations");
        std::set<int> expectedComponents;
        std::set<std::pair<int,int>> expectedAges;
        for (char a : group) {
            const int id=-1-(a-'A');
            const auto c=agentComponents.find(id);
            if(c==agentComponents.end())throw std::runtime_error("Distributed group member missing from observation map");
            expectedComponents.insert(c->second.begin(),c->second.end());
            const auto t=agentEventAges.find(id);
            if(t!=agentEventAges.end())expectedAges.insert(t->second.begin(),t->second.end());
        }
        const int g=-1-('G'-'A');
        const auto c=agentComponents.find(g);
        if(c==agentComponents.end() || std::set<int>(c->second.begin(),c->second.end())!=expectedComponents)
            throw std::runtime_error("Distributed group G must equal the union of the declared member components");
        const auto t=agentEventAges.find(g);
        std::set<std::pair<int,int>> actualAges;
        if(t!=agentEventAges.end())actualAges.insert(t->second.begin(),t->second.end());
        if(actualAges!=expectedAges)throw std::runtime_error("Distributed group G must equal the union of the declared member age observations");
    }


    if (alignedHistory && localRecall)
        throw std::runtime_error("--k-agent-history and --k-agent-local-recall are mutually exclusive");
    if (localRecall && agentComponents.empty())
        throw std::runtime_error("--k-agent-local-recall requires --k-agent-map");
    if (alignedHistory && agentComponents.empty())
        throw std::runtime_error("--k-agent-history requires --k-agent-map");
    // No silent policy changes on old component-only K queries.
    if (!ageQuantumSmt.empty() && agentEventAges.empty())
        throw std::runtime_error("--k-age-quantum requires --k-agent-map with | ages monitor@clock declarations");
}

void EfoTransl::checkEfoFormula(string const& fileName)
{
    const EfoForm* formula = model.getFormula();
    useKnowledge = hasK(formula->getTree());
    if (useKnowledge) {
        validateKFragment(formula->getTree());
        if (formula->getTree()->getOp() != opEF) {
            throw std::runtime_error("K fragment must have EF as outermost operator");
        }
        if (!Options::initialPath() || Options::actionFirst()) {
            throw std::runtime_error("K requires initial paths and default time-first semantics");
        }
    }
    // A C2 unfolding requires three independent symbolic paths:
    // one concrete root plus two quantifier-bound alternatives.
    LL = useKnowledge ? std::max(2, 1 + maximumCommonDepth(formula->getTree())) : 1;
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

    of << (useKnowledge ? "(set-logic ALL)\n\n" : "(set-logic QF_LIRA)\n\n");

    // Deklaracje zmiennych: declare-const jest krótszy niż declare-fun () Type
    for (int j = 0; j < (useKnowledge ? 1 : LL); ++j) {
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
        for (int j = 0; j < (useKnowledge ? 1 : LL); ++j) {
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
        for (int j = 0; j < (useKnowledge ? 1 : LL); ++j) {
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
        if (useKnowledge && pathNr >= 1) {
            // Path 1 is bound by a per-depth SMT universal quantifier, not asserted globally.
            auto p = static_cast<size_t>(pathNr);
            for (int depth = 0; depth <= k; ++depth)
                paths[p].push_back(model.genSymState(pathNr, depth));
        } else {
            createSymbPath(pathNr, of);
        }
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
    BoolForm g = not transl(f, depth, pathNr);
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
        case opCommon: {
            if (pathNr != 0)
                throw std::runtime_error("C-depth inside another epistemic operator is unsupported");
            g = boundedCommon(node->getLeft(), node->getVarNr(), depth);
            break;
        }
        case opKnow: {
            if (pathNr != 0) throw std::runtime_error("Nested K is unsupported");
            g = boundedKnowledge(node->getLeft(), node->getVarNr(), depth);
            break;
        }
        case opPoss: {
            if (pathNr != 0) throw std::runtime_error("Nested epistemic operator is unsupported");
            g = boundedPossibility(node->getLeft(), node->getVarNr(), depth);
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



// --- Bounded epistemic fragment (v43 K bridge) ---
// A symbolic path is a prefix of exactly `depth` transitions. Quantified
// alternative prefixes are initial and obey the SAME native model relation.
// This is synchronous perfect-recall equality of one component's local states
// and its own actions. Optional timed mode adds equality of elapsed time steps.
// No attacker-wide observation or temporal stuttering is claimed.

string EfoTransl::smtAnd(const vector<string>& parts)
{
    if (parts.empty()) return "true";
    string out = "(and";
    for (const auto& part : parts) out += " " + part;
    return out + ")";
}

bool EfoTransl::hasK(const Node* node) const
{
    return node && ((node->getOp() == opKnow || node->getOp() == opPoss || node->getOp() == opCommon) || hasK(node->getLeft()) || hasK(node->getRight()));
}

int EfoTransl::maximumCommonDepth(const Node* node) const
{
    if (!node) return 0;
    return std::max(node->getOp()==opCommon ? node->getVarNr() : 0,
                    std::max(maximumCommonDepth(node->getLeft()),maximumCommonDepth(node->getRight())));
}

void EfoTransl::validateKFragment(const Node* node, bool insideK) const
{
    if (!node) return;
    if (node->getOp() == opCommon) {
        if (insideK) throw std::runtime_error("Nested C-depth is unsupported");
        if (node->getVarNr() < 1 || node->getVarNr() > 2)
            throw std::runtime_error("C-depth supported at one/two epistemic links only");
        if (agentComponents.find(-1)==agentComponents.end() ||
            agentComponents.find(-2)==agentComponents.end())
            throw std::runtime_error("C-depth requires A and B in --k-agent-map");
        if (alignedHistory || localRecall)
            throw std::runtime_error("C-depth currently supports endpoint observation policy only");
        validateKFragment(node->getLeft(), true);
        return;
    }
    if (node->getOp() == opKnow || node->getOp() == opPoss) {
        if (insideK) throw std::runtime_error("Nested K is not supported");
        int observer = node->getVarNr();
        if (observer >= model.getNrOfComp() ||
            (observer < 0 && agentComponents.find(observer) == agentComponents.end()))
            throw std::runtime_error("K observer outside range or missing from --k-agent-map");
        validateKFragment(node->getLeft(), true);
        return;
    }
    if (insideK && node->getOp() == opEF)
        throw std::runtime_error("Temporal operators inside K are not supported");
    validateKFragment(node->getLeft(), insideK);
    validateKFragment(node->getRight(), insideK);
}

// TimeSec-K experimental finite epistemic unfolding, NOT exact common knowledge.
// C_h phi := AND_{0 <= j <= h} E_G^j phi.  The successor relation uses
// the original, endpoint-only observer maps for A and B and the same bounded
// timed paths as K; quantifiers range over all initial paths up to k steps.
// In particular a bounded SAT witness for ~C_h implies failure of exact C in
// the same bounded execution universe (because C -> C_h); SAT for C_h
// does NOT prove exact C, and UNSAT for ~C_h does NOT prove exact C
// unless closure is separately proved stable.
string EfoTransl::bindersAt(int pathNr, int depth) const
{
    string out;
    for (int m=0;m<=depth;++m) {
        for (int n=0;n<model.getNrOfComp();++n) {
            out += " (" + Variables::getVar("w",pathNr,m,n) + " Int)";
            out += " (" + Variables::getVar("a",pathNr,m,n) + " Int)";
        }
        for (int n=0;n<model.getNrOrgClocks();++n)
            out += " (" + Variables::getVar("x",pathNr,m,n) + " Real)";
        out += " (" + Variables::getVar("t",pathNr,m) + " Real)";
    }
    return out;
}

string EfoTransl::domainsAt(int pathNr,int depth) const
{
    vector<string> dom;
    for (int m=0;m<=depth;++m) {
        for (int n=0;n<model.getNrOfComp();++n) {
            const string w=Variables::getVar("w",pathNr,m,n);
            const string a=Variables::getVar("a",pathNr,m,n);
            dom.push_back("(>= "+w+" 0)");
            dom.push_back("(<= "+w+" "+to_string(model.getNrOfLocInComp(n)-1)+")");
            dom.push_back("(>= "+a+" 0)");
            dom.push_back("(<= "+a+" "+to_string(model.getMaxActionInComp(n))+")");
        }
        for (int n=0;n<model.getNrOrgClocks();++n)
            dom.push_back("(>= "+Variables::getVar("x",pathNr,m,n)+" 0)");
        dom.push_back("(>= "+Variables::getVar("t",pathNr,m)+" 0)");
    }
    return smtAnd(dom);
}

string EfoTransl::prefixAt(int pathNr,int depth) const
{
    vector<string> parts;
    parts.push_back(domainsAt(pathNr,depth));
    parts.push_back(model.initialState(paths[static_cast<size_t>(pathNr)][0]).getBf());
    for (int j=0;j<depth;++j) {
        auto p=static_cast<size_t>(pathNr), d=static_cast<size_t>(j);
        parts.push_back((j%2==0 ? model.timeSucc(paths[p][d],paths[p][d+1])
                                : model.actionSucc(paths[p][d],paths[p][d+1])).getBf());
    }
    return smtAnd(parts);
}

BoolForm EfoTransl::commonUnfold(const Node* proposition,int rounds,int sourcePath,int sourceDepth)
{
    if (sourcePath < 0 || sourcePath >= LL || rounds < 0 || rounds > 2)
        throw std::runtime_error("Internal C-depth path/round error");
    vector<string> conditions;
    // Include j=0: reflexivity is crucial for the standard S5 interpretation.
    conditions.push_back(transl(proposition,sourceDepth,sourcePath).getBf());
    if (rounds>0) {
        const int nextPath=sourcePath+1;
        if (nextPath>=LL) throw std::runtime_error("Missing C-depth symbolic path");
        for (int agent : {-1,-2}) {
            // Endpoint observation is compatible with unequal prefix lengths.
            for (int altDepth=0;altDepth<=k;++altDepth) {
                const string premise=smtAnd({prefixAt(nextPath,altDepth),
                    namedAgentObservationAt(agent,sourcePath,sourceDepth,nextPath,altDepth)});
                const string continuation=commonUnfold(proposition,rounds-1,nextPath,altDepth).getBf();
                conditions.push_back("(forall ("+bindersAt(nextPath,altDepth)+") (=> "+premise+" "+continuation+"))");
            }
        }
    }
    return BoolForm(smtAnd(conditions));
}

BoolForm EfoTransl::boundedCommon(const Node* proposition,int rounds,int depth)
{
    if (rounds < 1 || rounds > 2 || !useKnowledge)
        throw std::runtime_error("C-depth requires 1 or 2 epistemic links");
    return commonUnfold(proposition,rounds,0,depth);
}

string EfoTransl::alternateBinders(int depth) const
{
    string out;
    for (int m = 0; m <= depth; ++m) {
        for (int n = 0; n < model.getNrOfComp(); ++n) {
            out += " (" + Variables::getVar("w", 1, m, n) + " Int)";
            out += " (" + Variables::getVar("a", 1, m, n) + " Int)";
        }
        for (int n = 0; n < model.getNrOrgClocks(); ++n)
            out += " (" + Variables::getVar("x", 1, m, n) + " Real)";
        out += " (" + Variables::getVar("t", 1, m) + " Real)";
    }
    return out;
}

string EfoTransl::alternateDomains(int depth) const
{
    vector<string> dom;
    for (int m = 0; m <= depth; ++m) {
        for (int n = 0; n < model.getNrOfComp(); ++n) {
            const string w = Variables::getVar("w", 1, m, n);
            const string a = Variables::getVar("a", 1, m, n);
            dom.push_back("(>= " + w + " 0)");
            dom.push_back("(<= " + w + " " + to_string(model.getNrOfLocInComp(n)-1) + ")");
            dom.push_back("(>= " + a + " 0)");
            dom.push_back("(<= " + a + " " + to_string(model.getMaxActionInComp(n)) + ")");
        }
        for (int n = 0; n < model.getNrOrgClocks(); ++n)
            dom.push_back("(>= " + Variables::getVar("x",1,m,n) + " 0)");
        dom.push_back("(>= " + Variables::getVar("t",1,m) + " 0)");
    }
    return smtAnd(dom);
}

string EfoTransl::alternatePrefix(int depth) const
{
    vector<string> parts;
    parts.push_back(alternateDomains(depth));
    parts.push_back(model.initialState(paths[1][0]).getBf());
    for (int j = 0; j < depth; ++j) {
        if (j % 2 == 0)
            parts.push_back(model.timeSucc(paths[1][static_cast<size_t>(j)],
                                           paths[1][static_cast<size_t>(j+1)]).getBf());
        else
            parts.push_back(model.actionSucc(paths[1][static_cast<size_t>(j)],
                                             paths[1][static_cast<size_t>(j+1)]).getBf());
    }
    return smtAnd(parts);
}

BoolForm EfoTransl::epistemicObservation(int observer, int depth) const
{
    vector<string> eqs;
    for (int j = 0; j <= depth; ++j) {
        // The agent observes its control state at every prefix point.
        eqs.push_back("(= " + Variables::getVar("w",0,j,observer) + " " +
                      Variables::getVar("w",1,j,observer) + ")");
        if (j > 0 && (j % 2 == 0)) { // action transition j-1 -> j
            eqs.push_back("(= " + Variables::getVar("a",0,j,observer) + " " +
                          Variables::getVar("a",1,j,observer) + ")");
        }
        if (timedKnowledge && j > 0 && (j % 2 == 1)) { // time transition
            eqs.push_back("(= " + Variables::getVar("t",0,j) + " " +
                          Variables::getVar("t",1,j) + ")");
        }
    }
    return BoolForm(smtAnd(eqs));
}

BoolForm EfoTransl::boundedKnowledge(const Node* proposition, int observer, int depth)
{
    if (!useKnowledge || paths.size() < 2)
        throw std::runtime_error("Internal error: missing quantified path");
    // Named observer: preserve endpoint semantics unless explicitly requested.
    // An aligned observer compares the full prefix-indexed local snapshots
    // and MUST use equal-length alternatives. It is not stutter-insensitive
    // asynchronous perfect recall.
    if (observer < 0) {
        if (alignedHistory) {
            const string phi = transl(proposition, depth, 1).getBf();
            const string premise = smtAnd({alternatePrefix(depth),
                                      namedAgentAlignedHistory(observer, depth)});
            return BoolForm("(forall (" + alternateBinders(depth) + ") (=> " +
                            premise + " " + phi + "))");
        }
        vector<string> obligations;
        for (int alt = 0; alt <= k; ++alt) {
            const string phi = transl(proposition, alt, 1).getBf();
            const string premise = smtAnd({alternatePrefix(alt),
                                  localRecall ? namedAgentLocalRecall(observer, depth, alt)
                                              : namedAgentObservation(observer, depth, alt)});
            obligations.push_back("(forall (" + alternateBinders(alt) + ") (=> " +
                                  premise + " " + phi + "))");
        }
        return BoolForm(smtAnd(obligations));
    }
    // The operand is propositional. Alternating and nested K are rejected.
    BoolForm phi = transl(proposition, depth, 1);
    const string admissible = smtAnd({alternatePrefix(depth),
                                        epistemicObservation(observer, depth).getBf()});
    const string quant = "(forall (" + alternateBinders(depth) + ") (=> " +
                         admissible + " " + phi.getBf() + "))";
    return BoolForm(quant);
}

BoolForm EfoTransl::boundedPossibility(const Node* proposition, int observer, int depth)
{
    if (!useKnowledge || paths.size() < 2)
        throw std::runtime_error("Internal error: missing existential alternative path");
    if (observer < 0) {
        if (alignedHistory) {
            const string phi = transl(proposition, depth, 1).getBf();
            const string witness = smtAnd({alternatePrefix(depth),
                                    namedAgentAlignedHistory(observer, depth), phi});
            return BoolForm("(exists (" + alternateBinders(depth) + ") " + witness + ")");
        }
        vector<string> witnesses;
        for (int alt = 0; alt <= k; ++alt) {
            const string phi = transl(proposition, alt, 1).getBf();
            const string witness = smtAnd({alternatePrefix(alt),
                                   localRecall ? namedAgentLocalRecall(observer, depth, alt)
                                               : namedAgentObservation(observer, depth, alt), phi});
            witnesses.push_back("(exists (" + alternateBinders(alt) + ") " + witness + ")");
        }
        string disjunction = "(or";
        for (const auto& w : witnesses) disjunction += " " + w;
        disjunction += ")";
        return BoolForm(disjunction);
    }
    // Legacy v44 component-indexed same-depth observation (separate semantics).
    const BoolForm phi = transl(proposition, depth, 1);
    const string witness = smtAnd({alternatePrefix(depth),
                                   epistemicObservation(observer, depth).getBf(),
                                   phi.getBf()});
    return BoolForm("(exists (" + alternateBinders(depth) + ") " + witness + ")");
}


// Named observer map format: one line per agent, e.g. `A: 3 4 5`.
// Every component must be an explicit, real model component; no guessing.
void EfoTransl::readAgentMap(const string& agentMapFile)
{
    if (agentMapFile.empty()) return;
    ifstream in(agentMapFile.c_str());
    if (!in) throw std::runtime_error("Cannot read agent observation map: " + agentMapFile);
    string line;
    int lineNo = 0;
    while (getline(in, line)) {
        ++lineNo;
        line = line.substr(0, line.find('#'));
        auto first = line.find_first_not_of(" \t\r\n");
        if (first == string::npos) continue;
        const size_t colon = line.find(':');
        if (colon == string::npos) throw std::runtime_error("Malformed agent map line " + to_string(lineNo));
        string name = line.substr(first, colon-first);
        name.erase(name.find_last_not_of(" \t")+1);
        if (name.length() != 1 || name[0] < 'A' || name[0] > 'Z')
            throw std::runtime_error("Agent map must use uppercase single-letter IDs A..Z");
        int observer = -1 - static_cast<int>(name[0] - 'A');
        if (agentComponents.find(observer) != agentComponents.end())
            throw std::runtime_error("Duplicate agent in observation map: " + name);
        string ids = line.substr(colon+1);
        // v48: optional explicit event-age policy after a separator:
        // A: <local-component-ids> | ages <event-monitor-component>@<clock-id> ...
        // The event flag must be among the declared local components. A
        // one-shot monitor's clock is compared ONLY when the flag is 1.
        string agesSpec;
        const auto bar = ids.find('|');
        if (bar != string::npos) {
            agesSpec = ids.substr(bar + 1);
            ids = ids.substr(0, bar);
            if (agesSpec.find('|') != string::npos)
                throw std::runtime_error("Multiple observation separators in map");
        }
        for (char& c : ids) if (c == ',') c = ' ';
        istringstream terms(ids);
        string token;
        std::set<int> unique;
        while (terms >> token) {
            if (token.empty() || !std::all_of(token.begin(),token.end(),[](unsigned char c){return std::isdigit(c);}))
                throw std::runtime_error("Invalid component number in map: " + token);
            int value;
            try { value = std::stoi(token); }
            catch (...) { throw std::runtime_error("Component index overflow in map"); }
            if (value < 0 || value >= model.getNrOfComp())
                throw std::runtime_error("Agent map component outside model: " + token);
            if (!unique.insert(value).second)
                throw std::runtime_error("Duplicate component in agent map");
        }
        if (unique.empty()) throw std::runtime_error("Empty agent component set: " + name);
        agentComponents[observer] = vector<int>(unique.begin(),unique.end());
        if (!agesSpec.empty()) {
            istringstream spec(agesSpec);
            string kind;
            if (!(spec >> kind) || kind != "ages")
                throw std::runtime_error("Expected `| ages monitor@clock ...` in observer map");
            string pair;
            std::set<int> seenMonitors;
            std::set<int> seenClocks;
            while (spec >> pair) {
                const auto at = pair.find('@');
                if (at == string::npos || at == 0 || at == pair.size()-1 ||
                    pair.find('@', at+1) != string::npos)
                    throw std::runtime_error("Bad event-age pair in agent map: " + pair);
                string a = pair.substr(0, at), b = pair.substr(at+1);
                if (!std::all_of(a.begin(),a.end(),[](unsigned char c){return std::isdigit(c);}) ||
                    !std::all_of(b.begin(),b.end(),[](unsigned char c){return std::isdigit(c);}))
                    throw std::runtime_error("Nonnumeric event-age pair in agent map: " + pair);
                int mon = -1, clk = -1;
                try { mon=std::stoi(a);clk=std::stoi(b); }
                catch (...) { throw std::runtime_error("Event-age index overflow: " + pair); }
                if (!unique.count(mon) || clk < 0 || clk >= model.getNrOrgClocks())
                    throw std::runtime_error("Event-age monitor/clock outside declared profile/model: " + pair);
                if (!seenMonitors.insert(mon).second || !seenClocks.insert(clk).second)
                    throw std::runtime_error("Duplicate event-age monitor or clock: " + pair);
                agentEventAges[observer].push_back({mon,clk});
            }
            if (agentEventAges[observer].empty())
                throw std::runtime_error("Empty event-age observation policy: " + name);
        }
    }
    if (agentComponents.empty()) throw std::runtime_error("Empty agent observation map");
}

string EfoTransl::elapsedTime(int pathNr, int depth) const
{
    string accum = "(+ 0";
    // In this engine transition 0->1, 2->3, ... is time elapse;
    // t at the arrival state of those transitions encodes elapsed duration.
    for (int j=1; j<=depth; j+=2)
        accum += " " + Variables::getVar("t",pathNr,j);
    return accum+")";
}

string EfoTransl::namedAgentObservation(int observer, int mainDepth, int altDepth) const
{
    return namedAgentObservationAt(observer, 0, mainDepth, 1, altDepth);
}

string EfoTransl::namedAgentObservationAt(int observer, int path0, int depth0, int path1, int depth1) const
{
    const auto it=agentComponents.find(observer);
    if (it==agentComponents.end()) throw std::runtime_error("Undefined named agent");
    vector<string> eqs;
    // Standard state-based relation: equality of the joint terminal local states
    // of all model components assigned to this agent. No history assumptions.
    for (int comp : it->second) {
        eqs.push_back("(= " + Variables::getVar("w",path0,depth0,comp) + " " +
                         Variables::getVar("w",path1,depth1,comp) + ")");
    }
    // One-shot role-local event age clocks are meaningful only if their
    // corresponding event has occurred. (When absent, clocks evolve since
    // initialization but are *not* visible event timestamps.) The monitor's
    // state is already equated above, so a single guard suffices.
    const auto ageIt=agentEventAges.find(observer);
    if (ageIt != agentEventAges.end()) {
        for (const auto& [mon,clk] : ageIt->second) {
            const string pFlag=Variables::getVar("w",path0,depth0,mon);
            const string aFlag=Variables::getVar("w",path1,depth1,mon);
            const string pAge=Variables::getVar("x",path0,depth0,clk);
            const string aAge=Variables::getVar("x",path1,depth1,clk);
            // SMT-LIB to_int has floor semantics, including on exact Real fractions.
            // Only observed one-shot events have meaningful ages; flags are
            // terminal states in the same local-component projection.
            const string left = ageQuantumSmt.empty() ? pAge : "(to_int (/ " + pAge + " " + ageQuantumSmt + "))";
            const string right = ageQuantumSmt.empty() ? aAge : "(to_int (/ " + aAge + " " + ageQuantumSmt + "))";
            eqs.push_back("(=> (and (= " + pFlag + " 1) (= " + aFlag + " 1)) (= " + left + " " + right + "))");
        }
    }
    if (timedKnowledge)
        eqs.push_back("(= " + elapsedTime(path0,depth0) + " " + elapsedTime(path1,depth1) + ")");
    return smtAnd(eqs);
}


// V53 experimental observation model: synchronous, index-aligned local
// history. Equality of components and (when both events occurred) event-age
// bins at every symbolic prefix state. This includes repeated observations
// on unobservable global time/action steps, so it is intentionally NOT the
// stutter-insensitive perfect-recall equivalence of local-event sequences.
string EfoTransl::namedAgentAlignedHistory(int observer, int depth) const
{
    vector<string> checkpoints;
    for (int j = 0; j <= depth; ++j)
        checkpoints.push_back(namedAgentObservation(observer, j, j));
    return smtAnd(checkpoints);
}


// V54 bounded stutter-reduced local perfect recall over sampled NTA states.
// For every path take the sequence of local snapshots at indices 0..depth,
// deleting adjacent repetitions. Equality of the reduced sequences is tested
// with a finite dynamic program on two *possibly different-length* prefixes.
// This is NOT an unbounded perfect recall/completeness theorem, and it does
// not silently suppress changes in observable event-age bins or visible time.
// Instead of introducing global free symbols inside forall/exists binders,
// we use sequential, lexically scoped SMT-LIB `let` bindings.  Each cell of
// the DP is shared, resulting in O((mainDepth+1)*(altDepth+1)) constraints.
string EfoTransl::namedAgentLocalRecall(int observer, int mainDepth, int altDepth) const
{
    const auto checkDepth = [&](int d) {
        if (d < 0 || d > k) throw std::runtime_error("V54 recall depth outside bound");
    };
    checkDepth(mainDepth);
    checkDepth(altDepth);
    string prefix, closures;
    const auto bind = [&](const string& var, const string& value) {
        prefix += "(let ((" + var + " " + value + ")) ";
        closures += ")";
    };
    const auto c0 = [](int i) { return "__v54_ch0_" + to_string(i); };
    const auto c1 = [](int j) { return "__v54_ch1_" + to_string(j); };
    const auto h = [](int i, int j) {
        return "__v54_eq_" + to_string(i) + "_" + to_string(j);
    };
    for (int i=1; i<=mainDepth; ++i) {
        bind(c0(i), "(not " + namedAgentObservationAt(observer, 0, i-1, 0, i) + ")");
    }
    for (int j=1; j<=altDepth; ++j) {
        bind(c1(j), "(not " + namedAgentObservationAt(observer, 1, j-1, 1, j) + ")");
    }
    for (int i=0; i<=mainDepth; ++i) {
        for (int j=0; j<=altDepth; ++j) {
            vector<string> choices;
            if (i==0 && j==0) {
                choices.push_back(namedAgentObservationAt(observer, 0, 0, 1, 0));
            } else {
                if (i>0)
                    choices.push_back("(and " + h(i-1,j) + " (not " + c0(i) + "))");
                if (j>0)
                    choices.push_back("(and " + h(i,j-1) + " (not " + c1(j) + "))");
                if (i>0 && j>0)
                    choices.push_back(smtAnd({h(i-1,j-1), c0(i), c1(j),
                        namedAgentObservationAt(observer, 0, i, 1, j)}));
            }
            string rhs;
            if (choices.size()==1) rhs=choices.front();
            else {
                rhs="(or";
                for (const string& x : choices) rhs += " " + x;
                rhs += ")";
            }
            bind(h(i,j),rhs);
        }
    }
    return prefix + h(mainDepth,altDepth) + closures;
}
