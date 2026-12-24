/* Author: Andrzej Zbrzezny (c) 2006 */
/* Released under the terms of the license contained in the file LICENSE */

#ifndef EFOFORM_H
#define EFOFORM_H

#include <set>
#include <vector>
#include <string>

using std::set, std::string, std::vector, std::ifstream;

enum EfoOper {
    opFalse, opTrue, opVar, opNeg, opCon, opDis, opEF, opErr
};

class Node
{
    friend class EfoForm;
public:
    Node(EfoOper op, int varNr, Node* left = nullptr, Node* right = nullptr);
    ~Node() = default;
    Node(const Node&) = delete;
    Node& operator=(const Node&) = delete;

    EfoOper getOp() const
    {
        return op;
    }
    const Node* getLeft() const
    {
        return left;
    }
    const Node* getRight() const
    {
        return right;
    }
    int getVarNr() const
    {
        return varNr;
    }
private:
    EfoOper op;
    int varNr; // nr zmiennej gdy op == opVar; 0 w p.p.
    Node* left;
    Node* right;
};

typedef set< int > SetOfInt;

class EfoForm
{
public:
    explicit EfoForm(const string&);
    EfoForm(const EfoForm&) = delete;
    EfoForm& operator=(const EfoForm&) = delete;
    ~EfoForm();
    EfoOper getOp() const;
    EfoForm getLeft() const;
    EfoForm getRight() const;
    const Node* getTree() const
    {
        return tree;
    }
    size_t getVarNr() const;
    size_t length() const;
    int getSpecLen(int k) const;
    void show() const;
    void showPreOrder() const;
    void createVarNumbers(SetOfInt&) const;
private:
    void dis(const EfoForm& b);
    Node* buildTree() const;   // buduje drzewo formuly
    void destroyTree(Node* node) const;
    void preOrder(Node*) const;
    int specLen(int k, Node* node) const;
private:
    string f;
    Node* tree = nullptr;
};

#endif

