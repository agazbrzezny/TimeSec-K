// Exact modal evaluation on a complete finite endpoint quotient supplied by SMT.
// Legacy input: p depth-root A B. General input (--eligible-root):
// p eligible-root obs_1 ... obs_n. Eligible-root includes the ROOT proposition;
// p is the TARGET proposition and need not equal it. --agents A,B,I,S etc.
#include <algorithm>
#include <iostream>
#include <queue>
#include <set>
#include <sstream>
#include <stdexcept>
#include <string>
#include <vector>
using namespace std;
struct World {
  bool p, root;
  vector<string> obs;
};
static vector<string> split(const string &s, char sep) {
  vector<string> v;
  istringstream in(s);
  string t;
  while (getline(in, t, sep))
    v.push_back(t);
  if (!s.empty() && s.back() == sep)
    v.push_back("");
  return v;
}
int main(int argc, char **argv) {
  try {
    if (argc < 2 || (string(argv[1]) != "--positive" && string(argv[1]) != "--negated"))
      throw runtime_error("Expected --positive or --negated");
    bool neg = string(argv[1]) == "--negated", eligible = false;
    string op = "C";
    vector<string> agents = {"A", "B"};
    for (int i = 2; i < argc; ++i) {
      string x = argv[i];
      if (x == "--eligible-root")
        eligible = true;
      else if (x == "--operator" && i + 1 < argc)
        op = argv[++i];
      else if (x == "--agents" && i + 1 < argc)
        agents = split(argv[++i], ',');
      else
        throw runtime_error("Unsupported finite quotient option");
    }
    if (agents.empty() || agents.size() > 4)
      throw runtime_error("Expected a nonempty group of A,B,I,S");
    set<string> unique;
    for (auto a : agents)
      if ((a != "A" && a != "B" && a != "I" && a != "S") || !unique.insert(a).second)
        throw runtime_error("Invalid or repeated observer");
    int individual = -1;
    if (op.size() == 2 && op[0] == 'K') {
      auto it = find(agents.begin(), agents.end(), op.substr(1));
      if (it == agents.end())
        throw runtime_error("Individual observer absent");
      individual = it - agents.begin();
    } else if (op == "K") {
      if (agents.size() != 1)
        throw runtime_error("K requires one observer");
      individual = 0;
    } else if (op != "C" && op != "E" && op != "D")
      throw runtime_error("Unsupported finite quotient operator");
    vector<World> worlds;
    string line;
    while (getline(cin, line)) {
      if (line.empty())
        continue;
      auto f = split(line, '\t');
      if (f.size() != 2 + agents.size() || (f[0] != "0" && f[0] != "1") ||
          (f[1] != "0" && f[1] != "1"))
        throw runtime_error("Malformed TSV finite quotient");
      vector<string> obs(f.begin() + 2, f.end());
      if (any_of(obs.begin(), obs.end(), [](const string &s) { return s.empty(); }))
        throw runtime_error("Empty observation");
      worlds.push_back({f[0] == "1", f[1] == "1" && (eligible || f[0] == "1"), obs});
      if (worlds.size() > 500)
        throw runtime_error("Exhaustive quotient cap exceeded");
    }
    if (worlds.empty())
      throw runtime_error("No worlds");
    const int n = static_cast<int>(worlds.size());
    auto shared = [&](int i, int j) {
      for (size_t a = 0; a < agents.size(); ++a)
        if (worlds[i].obs[a] == worlds[j].obs[a])
          return agents[a];
      return string();
    };
    vector<int> group(n, -1);
    vector<vector<int>> comps;
    for (int s = 0; s < n; s++)
      if (group[s] == -1) {
        int g = static_cast<int>(comps.size());
        comps.emplace_back();
        queue<int> q;
        q.push(s);
        group[s] = g;
        while (!q.empty()) {
          int i = q.front();
          q.pop();
          comps[g].push_back(i);
          for (int j = 0; j < n; j++)
            if (group[j] == -1 && !shared(i, j).empty()) {
              group[j] = g;
              q.push(j);
            }
        }
      }
    vector<bool> allp(comps.size(), true);
    for (int i = 0; i < n; ++i)
      if (!worlds[i].p)
        allp[group[i]] = false;
    auto accessible = [&](int i, int j) {
      if (op == "C")
        return group[i] == group[j];
      if (individual >= 0)
        return worlds[i].obs[individual] == worlds[j].obs[individual];
      if (op == "D")
        return worlds[i].obs == worlds[j].obs;
      return !shared(i, j).empty();
    };
    auto knows = [&](int i) {
      if (op == "C")
        return bool(allp[group[i]]);
      for (int j = 0; j < n; ++j)
        if (accessible(i, j) && !worlds[j].p)
          return false;
      return true;
    };
    int root = -1, counter = -1;
    vector<bool> truth;
    for (int i = 0; i < n; i++) {
      bool t = knows(i);
      truth.push_back(t);
      if (root < 0 && worlds[i].root && (neg != t))
        root = i;
    }
    if (root >= 0 && neg)
      for (int j = 0; j < n; ++j)
        if (accessible(root, j) && !worlds[j].p) {
          counter = j;
          break;
        }
    vector<int> path;
    vector<string> link;
    if (root >= 0 && counter >= 0 && op != "C") {
      path = {root, counter};
      string via;
      if (op == "D") {
        for (auto a : agents) {
          if (!via.empty())
            via += '&';
          via += a;
        }
      } else
        via = individual >= 0 ? agents[individual] : shared(root, counter);
      link = {via};
    }
    if (root >= 0 && counter >= 0 && op == "C") {
      vector<int> parent(n, -1);
      vector<string> via(n);
      queue<int> q;
      parent[root] = root;
      q.push(root);
      while (!q.empty() && parent[counter] < 0) {
        int i = q.front();
        q.pop();
        for (int j = 0; j < n; j++)
          if (parent[j] < 0) {
            string agent = shared(i, j);
            if (!agent.empty()) {
              parent[j] = i;
              via[j] = agent;
              q.push(j);
            }
          }
      }
      if (parent[counter] < 0)
        throw runtime_error("Closure path reconstruction failed");
      for (int j = counter; j != root; j = parent[j]) {
        path.push_back(j);
        link.push_back(via[j]);
      }
      path.push_back(root);
      reverse(path.begin(), path.end());
      reverse(link.begin(), link.end());
    }
    cout << "{\"exists_root\":" << (root >= 0 ? "true" : "false") << ",\"world_count\":" << n
         << ",\"component_count\":" << comps.size() << ",\"root_index\":" << root
         << ",\"falsifying_world_index\":" << counter << ",\"operator\":\"" << op
         << "\",\"closure\":\""
         << (op == "C"   ? "reflexive-transitive-union"
             : op == "D" ? "intersection"
             : op == "E" ? "union"
                         : "individual-equivalence")
         << "\",\"truth_values\":[";
    for (size_t i = 0; i < truth.size(); i++) {
      if (i)
        cout << ",";
      cout << (truth[i] ? "true" : "false");
    }
    cout << "],\"witness_path\":[";
    for (size_t i = 0; i < path.size(); i++) {
      if (i)
        cout << ",";
      cout << path[i];
    }
    cout << "],\"witness_agent_links\":[";
    for (size_t i = 0; i < link.size(); i++) {
      if (i)
        cout << ",";
      cout << "\"" << link[i] << "\"";
    }
    cout << "]}" << endl;
    return 0;
  } catch (const exception &e) {
    cerr << e.what() << endl;
    return 2;
  }
}
