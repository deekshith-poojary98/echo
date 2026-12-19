from __future__ import annotations

from echo.errors import ParseError, SourceLocation
from echo.frontend.ast.nodes import (
    Argument,
    AssignmentStatement,
    BinaryExpression,
    BreakStatement,
    CallExpression,
    ClassConstruction,
    ClassDeclaration,
    ClassField,
    CompoundAssignment,
    ContinueStatement,
    DestructureAssignment,
    DestructureDeclaration,
    ExportDeclaration,
    Expression,
    ExpressionStatement,
    ForStatement,
    ForeachStatement,
    FunctionDeclaration,
    FunctionType,
    HashLiteral,
    HashPair,
    HashPattern,
    IfExpression,
    IfStatement,
    ImportDeclaration,
    IndexAssignment,
    IndexCompoundAssignment,
    IndexExpression,
    InterfaceDeclaration,
    InterfaceMethod,
    LambdaExpression,
    ListLiteral,
    ListPattern,
    LiteralExpression,
    LiteralPattern,
    MemberAssignment,
    MemberCompoundAssignment,
    MemberExpression,
    NamePattern,
    ObjectType,
    Parameter,
    Pattern,
    Program,
    RangeExpression,
    ReturnStatement,
    SliceExpression,
    Statement,
    StringInterpolation,
    StringLiteralExpression,
    SwitchArm,
    SwitchStatement,
    TypeAliasStatement,
    TypeAnnotation,
    TypeName,
    TypePattern,
    UnaryExpression,
    UnionType,
    UseStatement,
    VariableDeclaration,
    VariableExpression,
    WatchStatement,
    WhileStatement,
    iter_name_patterns,
    pattern_container_type,
)
from echo.frontend.tokens import COMPOUND_OPS, Token, TokenType


class Parser:
    def __init__(self, tokens: list[Token]):
        self.tokens = tokens
        self.pos = 0
        self._allow_class_construction = True
        self._newline_postfix_line: int | None = None

    def parse(self) -> Program:
        statements: list[Statement] = []
        location = self._location(self._peek())
        try:
            while not self._check(TokenType.EOF):
                statements.append(self.parse_statement())
            return Program(location, statements)
        except RecursionError as exc:
            # Nested parens, lists, and calls recurse through the expression
            # grammar. CLI / loader / LSP only catch EchoError, so this must
            # not leak a Python RecursionError.
            raise ParseError(
                "Expression nested too deeply",
                self._location(self._peek()),
                code="E1100",
            ) from exc

    def parse_statement(self) -> Statement:
        token = self._peek()
        if token.type == TokenType.IF:
            return self.parse_if()
        if token.type == TokenType.SWITCH:
            return self.parse_switch()
        if token.type == TokenType.WHILE:
            return self.parse_while()
        if token.type == TokenType.FOR:
            return self.parse_for()
        if token.type == TokenType.FOREACH:
            return self.parse_foreach()
        if token.type == TokenType.FN:
            if self._check_offset(1, TokenType.LEFT_PAREN):
                expr = self.parse_expression()
                self._expect(TokenType.SEMICOLON, ";")
                return ExpressionStatement(expr.location, expr)
            return self.parse_function()
        if token.type == TokenType.IMPORT:
            return self.parse_import()
        if token.type == TokenType.EXPORT:
            return self.parse_export()
        if token.type == TokenType.CONST:
            return self.parse_const()
        if token.type == TokenType.USE:
            return self.parse_use()
        if token.type == TokenType.WATCH:
            return self.parse_watch()
        if token.type == TokenType.TYPE_KW:
            if self._check_offset(1, TokenType.LEFT_PAREN):
                expr = self.parse_expression()
                self._expect(TokenType.SEMICOLON, ";")
                return ExpressionStatement(expr.location, expr)
            return self.parse_type_alias()
        if token.type == TokenType.CLASS:
            return self.parse_class()
        if token.type == TokenType.INTERFACE:
            return self.parse_interface()
        if token.type == TokenType.RETURN:
            return self.parse_return()
        if token.type == TokenType.BREAK:
            return self.parse_break()
        if token.type == TokenType.CONTINUE:
            return self.parse_continue()
        return self.parse_assignment_or_expr()

    def parse_assignment_or_expr(self) -> Statement:
        if self._check(TokenType.LEFT_BRACKET, TokenType.LEFT_BRACE) and self._pattern_then_equal():
            return self._parse_destructure_statement(const=False)

        if self._is_name(self._peek()) and self._check_offset(1, TokenType.COLON):
            name_token = self._advance()
            self._advance()
            declared_type = self._parse_type()
            if isinstance(declared_type, TypeName) and declared_type.name == "void":
                raise ParseError("Cannot use 'void' as a variable type", name_token.location)
            self._expect(TokenType.EQUAL, "=")
            value = self.parse_expression()
            self._expect(TokenType.SEMICOLON, ";")
            return VariableDeclaration(name_token.location, name_token.lexeme, declared_type, value, False)

        if self._is_name(self._peek()) and self._check_offset(1, TokenType.EQUAL):
            name_token = self._advance()
            self._advance()
            value = self.parse_expression()
            self._expect(TokenType.SEMICOLON, ";")
            return AssignmentStatement(name_token.location, name_token.lexeme, value)

        if self._is_name(self._peek()) and self._peek_offset(1) is not None and self._peek_offset(1).type in COMPOUND_OPS:
            name_token = self._advance()
            operator = self._advance()
            value = self.parse_expression()
            self._expect(TokenType.SEMICOLON, ";")
            return CompoundAssignment(name_token.location, name_token.lexeme, operator, value)

        if self._is_name(self._peek()) and self._check_offset(1, TokenType.DOT):
            saved = self.pos
            object_token = self._advance()
            self._advance()
            if self._is_name(self._peek()) and self._check_offset(1, TokenType.EQUAL):
                field_token = self._advance()
                self._advance()
                value = self.parse_expression()
                self._expect(TokenType.SEMICOLON, ";")
                return MemberAssignment(
                    object_token.location,
                    VariableExpression(object_token.location, object_token.lexeme),
                    field_token.lexeme,
                    value,
                )
            if (
                self._is_name(self._peek())
                and self._peek_offset(1) is not None
                and self._peek_offset(1).type in COMPOUND_OPS
            ):
                field_token = self._advance()
                operator = self._advance()
                value = self.parse_expression()
                self._expect(TokenType.SEMICOLON, ";")
                return MemberCompoundAssignment(
                    object_token.location,
                    VariableExpression(object_token.location, object_token.lexeme),
                    field_token.lexeme,
                    operator,
                    value,
                )
            self.pos = saved

        if self._is_name(self._peek()) and self._check_offset(1, TokenType.LEFT_BRACKET):
            saved = self.pos
            name_token = self._advance()
            indices = []
            while self._match(TokenType.LEFT_BRACKET):
                indices.append(self.parse_expression())
                self._expect(TokenType.RIGHT_BRACKET, "]")
            if self._match(TokenType.EQUAL):
                value = self.parse_expression()
                self._expect(TokenType.SEMICOLON, ";")
                return IndexAssignment(name_token.location, name_token.lexeme, indices, value)
            if self._peek().type in COMPOUND_OPS:
                operator = self._advance()
                value = self.parse_expression()
                self._expect(TokenType.SEMICOLON, ";")
                return IndexCompoundAssignment(
                    name_token.location,
                    name_token.lexeme,
                    indices,
                    operator,
                    value,
                )
            self.pos = saved

        expr = self.parse_expression()
        self._expect(TokenType.SEMICOLON, ";")
        return ExpressionStatement(expr.location, expr)

    def parse_function(self) -> FunctionDeclaration:
        fn_token = self._expect(TokenType.FN, "fn")
        name = self._expect_name("function name")
        self._expect(TokenType.LEFT_PAREN, "(")
        parameters = self._parse_parameters()
        self._expect(TokenType.RIGHT_PAREN, ")")

        return_type = None
        if self._match(TokenType.ARROW):
            return_type = self._parse_type()

        if self._match(TokenType.FAT_ARROW):
            body_expr = self.parse_expression()
            self._expect(TokenType.SEMICOLON, ";")
            return FunctionDeclaration(fn_token.location, name, parameters, body_expr, True, return_type)

        self._expect(TokenType.LEFT_BRACE, "{")
        body = self._parse_block_body()
        self._expect(TokenType.RIGHT_BRACE, "}")
        return FunctionDeclaration(fn_token.location, name, parameters, body, False, return_type)

    def _parse_expression_before_block(self) -> Expression:
        """Parse an expression that is followed by a `{` body (if/while/switch/foreach)."""
        previous = self._allow_class_construction
        self._allow_class_construction = False
        try:
            return self.parse_expression()
        finally:
            self._allow_class_construction = previous

    def parse_if(self) -> IfStatement:
        token = self._expect(TokenType.IF, "if")
        condition = self._parse_expression_before_block()
        self._expect(TokenType.LEFT_BRACE, "{")
        then_branch = self._parse_block_body()
        self._expect(TokenType.RIGHT_BRACE, "}")
        else_branch = None
        if self._match(TokenType.ELSE):
            if self._check(TokenType.IF):
                else_branch = [self.parse_if()]
            else:
                self._expect(TokenType.LEFT_BRACE, "{")
                else_branch = self._parse_block_body()
                self._expect(TokenType.RIGHT_BRACE, "}")
        return IfStatement(token.location, condition, then_branch, else_branch)

    def parse_switch(self) -> SwitchStatement:
        token = self._expect(TokenType.SWITCH, "switch")
        discriminant = self._parse_expression_before_block()
        self._expect(TokenType.LEFT_BRACE, "{")
        arms: list[SwitchArm] = []
        seen_else = False
        while not self._check(TokenType.RIGHT_BRACE) and not self._check(TokenType.EOF):
            arm_location = self._peek().location
            if self._match(TokenType.ELSE):
                if seen_else:
                    raise ParseError("switch already has an else arm", arm_location)
                seen_else = True
                self._expect(TokenType.LEFT_BRACE, "{")
                body = self._parse_block_body()
                self._expect(TokenType.RIGHT_BRACE, "}")
                arms.append(SwitchArm(arm_location, None, body))
                continue
            if seen_else:
                raise ParseError("else must be the last switch arm", arm_location)
            pattern = self._parse_switch_pattern()
            self._expect(TokenType.LEFT_BRACE, "{")
            body = self._parse_block_body()
            self._expect(TokenType.RIGHT_BRACE, "}")
            arms.append(SwitchArm(pattern.location, pattern, body))
        self._expect(TokenType.RIGHT_BRACE, "}")
        if not arms:
            raise ParseError("switch requires at least one arm", token.location)
        return SwitchStatement(token.location, discriminant, arms)

    def _parse_switch_pattern(self) -> Pattern:
        token = self._peek()
        if token.type == TokenType.LEFT_BRACKET:
            return self._parse_list_pattern(require_types=True)
        if token.type == TokenType.LEFT_BRACE:
            return self._parse_hash_pattern(require_types=True)
        if token.type in (TokenType.TRUE, TokenType.FALSE, TokenType.NULL, TokenType.INTEGER, TokenType.FLOAT, TokenType.STRING):
            self._advance()
            if token.type == TokenType.TRUE:
                value: object = True
            elif token.type == TokenType.FALSE:
                value = False
            elif token.type == TokenType.NULL:
                value = None
            elif token.type in (TokenType.INTEGER, TokenType.FLOAT):
                value = self._number_literal_value(token)
            else:
                value = token.lexeme
            return LiteralPattern(token.location, value)
        if (
            token.type in (TokenType.TYPE, TokenType.FN, TokenType.EXACT)
            or self._is_name(token)
        ):
            type_annotation = self._parse_type()
            binding = None
            if self._is_name(self._peek()) and self._check_offset(1, TokenType.LEFT_BRACE):
                binding = self._expect_name("switch binding name")
            return TypePattern(type_annotation.location, type_annotation, binding)
        raise ParseError(
            "Expected a switch pattern (literal, type, or destructuring)",
            token.location,
            help_text='Write 0 { ... }, int n { ... }, or [a: int, b: int] { ... }.',
        )

    def parse_while(self) -> WhileStatement:
        token = self._expect(TokenType.WHILE, "while")
        condition = self._parse_expression_before_block()
        self._expect(TokenType.LEFT_BRACE, "{")
        body = self._parse_block_body()
        self._expect(TokenType.RIGHT_BRACE, "}")
        return WhileStatement(token.location, condition, body)

    def parse_for(self) -> ForStatement:
        token = self._expect(TokenType.FOR, "for")
        var = self._expect_name("loop variable")
        self._expect(TokenType.COLON, ":")
        var_type = self._parse_type()
        self._expect(TokenType.IN, "in")
        range_expr = self._parse_expression_before_block()
        if not isinstance(range_expr, RangeExpression):
            raise ParseError("Expected '..' or '...' in for-range", range_expr.location)
        self._expect(TokenType.LEFT_BRACE, "{")
        body = self._parse_block_body()
        self._expect(TokenType.RIGHT_BRACE, "}")
        return ForStatement(
            token.location,
            var,
            var_type,
            range_expr.start,
            range_expr.end,
            range_expr.step,
            range_expr.inclusive,
            body,
        )

    def parse_foreach(self) -> ForeachStatement:
        token = self._expect(TokenType.FOREACH, "foreach")
        var = self._expect_name("loop variable")
        self._expect(TokenType.COLON, ":")
        var_type = self._parse_type()
        self._expect(TokenType.IN, "in")
        iterable = self._parse_expression_before_block()
        self._expect(TokenType.LEFT_BRACE, "{")
        body = self._parse_block_body()
        self._expect(TokenType.RIGHT_BRACE, "}")
        return ForeachStatement(token.location, var, var_type, iterable, body)

    def parse_return(self) -> ReturnStatement:
        token = self._expect(TokenType.RETURN, "return")
        value = None
        # Optional `;` (newline / `}` / EOF) must end a bare `return`. Otherwise
        # `return\nsay("x")` parsed `say("x")` as the return value and ran it.
        if not self._check(TokenType.SEMICOLON) and not self._asi_inserts_semicolon():
            value = self.parse_expression()
        self._expect(TokenType.SEMICOLON, ";")
        return ReturnStatement(token.location, value)

    def parse_break(self) -> BreakStatement:
        token = self._expect(TokenType.BREAK, "break")
        self._expect(TokenType.SEMICOLON, ";")
        return BreakStatement(token.location)

    def parse_continue(self) -> ContinueStatement:
        token = self._expect(TokenType.CONTINUE, "continue")
        self._expect(TokenType.SEMICOLON, ";")
        return ContinueStatement(token.location)

    def parse_import(self) -> ImportDeclaration:
        token = self._expect(TokenType.IMPORT, "import")
        name = self._expect_name("imported name")
        self._expect(TokenType.FROM, "from")
        module_token = self._peek()
        if module_token.type != TokenType.STRING:
            raise ParseError("Expected module name string", module_token.location)
        self._advance()
        if self._check(TokenType.INTERPOLATION_START):
            raise ParseError("Module name must be a plain string", self._peek().location)
        self._expect(TokenType.SEMICOLON, ";")
        return ImportDeclaration(token.location, name, module_token.lexeme)

    def parse_export(self) -> ExportDeclaration:
        token = self._expect(TokenType.EXPORT, "export")
        if self._check(TokenType.FN):
            declaration = self.parse_function()
            return ExportDeclaration(token.location, declaration.name, declaration)
        if self._check(TokenType.CLASS):
            declaration = self.parse_class()
            return ExportDeclaration(token.location, declaration.name, declaration)
        if self._check(TokenType.INTERFACE):
            declaration = self.parse_interface()
            return ExportDeclaration(token.location, declaration.name, declaration)
        if self._check(TokenType.CONST):
            declaration = self.parse_const()
            if isinstance(declaration, DestructureDeclaration):
                raise ParseError(
                    "export of a destructuring declaration is not supported",
                    declaration.location,
                    help_text="Export each name separately after declaring it.",
                )
            return ExportDeclaration(token.location, declaration.name, declaration)
        name_token = self._expect_name_token("exported name")
        if self._match(TokenType.COLON):
            declared_type = self._parse_type()
            if isinstance(declared_type, TypeName) and declared_type.name == "void":
                raise ParseError("Cannot use 'void' as a variable type", name_token.location)
            self._expect(TokenType.EQUAL, "=")
            value = self.parse_expression()
            self._expect(TokenType.SEMICOLON, ";")
            declaration = VariableDeclaration(name_token.location, name_token.lexeme, declared_type, value)
            return ExportDeclaration(token.location, name_token.lexeme, declaration)
        self._expect(TokenType.SEMICOLON, ";")
        return ExportDeclaration(token.location, name_token.lexeme)

    def parse_const(self) -> VariableDeclaration | DestructureDeclaration:
        token = self._expect(TokenType.CONST, "const")
        if self._check(TokenType.LEFT_BRACKET, TokenType.LEFT_BRACE):
            return self._parse_destructure_statement(const=True, location=token.location)
        name_token = self._expect_name_token("variable name")
        self._expect(TokenType.COLON, ":")
        declared_type = self._parse_type()
        if isinstance(declared_type, TypeName) and declared_type.name == "void":
            raise ParseError("Cannot use 'void' as a variable type", name_token.location)
        if not self._match(TokenType.EQUAL):
            raise ParseError(
                f"const binding '{name_token.lexeme}' must be initialized",
                name_token.location,
                help_text="Write const name: T = expr; — a value is required.",
            )
        value = self.parse_expression()
        self._expect(TokenType.SEMICOLON, ";")
        return VariableDeclaration(token.location, name_token.lexeme, declared_type, value, True)

    def parse_use(self) -> UseStatement:
        token = self._expect(TokenType.USE, "use")
        mutable = bool(self._match(TokenType.MUT))
        names = [self._expect_name("variable name")]
        while self._match(TokenType.COMMA):
            names.append(self._expect_name("variable name"))
        self._expect(TokenType.SEMICOLON, ";")
        return UseStatement(token.location, names, mutable)

    def parse_watch(self) -> WatchStatement:
        token = self._expect(TokenType.WATCH, "watch")
        names = [self._expect_name("variable name")]
        while self._match(TokenType.COMMA):
            names.append(self._expect_name("variable name"))
        self._expect(TokenType.SEMICOLON, ";")
        return WatchStatement(token.location, names)

    def parse_type_alias(self) -> TypeAliasStatement:
        token = self._expect(TokenType.TYPE_KW, "type")
        name_token = self._expect_name_token("type alias name")
        self._expect(TokenType.EQUAL, "=")
        target = self._parse_type()
        self._expect(TokenType.SEMICOLON, ";")
        if name_token.lexeme in {"int", "float", "str", "bool", "dynamic", "list", "hash", "void"}:
            raise ParseError(f"Cannot redefine built-in type '{name_token.lexeme}'", name_token.location)
        return TypeAliasStatement(token.location, name_token.lexeme, target)

    def parse_class(self) -> ClassDeclaration:
        token = self._expect(TokenType.CLASS, "class")
        name_token = self._expect_name_token("class name")
        if name_token.lexeme in {"int", "float", "str", "bool", "dynamic", "list", "hash", "void"}:
            raise ParseError(f"Cannot redefine built-in type '{name_token.lexeme}'", name_token.location)
        implements: list[str] = []
        if self._match(TokenType.IMPLEMENTS):
            seen: set[str] = set()
            while True:
                iface = self._expect_name_token("interface name")
                if iface.lexeme in seen:
                    raise ParseError(
                        f"Duplicate interface '{iface.lexeme}' in implements list",
                        iface.location,
                    )
                seen.add(iface.lexeme)
                implements.append(iface.lexeme)
                if not self._match(TokenType.COMMA):
                    break
        self._expect(TokenType.LEFT_BRACE, "{")
        fields: list[ClassField] = []
        methods: list[FunctionDeclaration] = []
        getters: list[FunctionDeclaration] = []
        setters: list[FunctionDeclaration] = []
        seen_fields: set[str] = set()
        seen_methods: set[str] = set()
        seen_getters: set[str] = set()
        seen_setters: set[str] = set()
        saw_new = False
        while not self._check(TokenType.RIGHT_BRACE) and not self._check(TokenType.EOF):
            is_private = False
            priv_location = None
            if self._check(TokenType.PRIV):
                priv_token = self._advance()
                is_private = True
                priv_location = priv_token.location
                if (
                    not self._check(TokenType.FN)
                    and not self._check(TokenType.NEW)
                    and not self._is_property_keyword()
                ):
                    raise ParseError(
                        "'priv' must precede 'fn', 'get', 'set', or appear on a field inside 'new { ... }'",
                        priv_location,
                    )
            if self._check(TokenType.FN):
                method = self._parse_method(name_token.lexeme)
                method.private = is_private
                if method.name in seen_methods:
                    raise ParseError(
                        f"Duplicate method '{method.name}' in class '{name_token.lexeme}'",
                        method.location,
                    )
                if method.name in seen_fields:
                    raise ParseError(
                        f"Method '{method.name}' conflicts with a field in class '{name_token.lexeme}'",
                        method.location,
                    )
                if method.name in seen_getters or method.name in seen_setters:
                    raise ParseError(
                        f"Method '{method.name}' conflicts with a property in class '{name_token.lexeme}'",
                        method.location,
                    )
                seen_methods.add(method.name)
                methods.append(method)
                continue
            if self._is_property_keyword():
                kind = self._peek().lexeme
                accessor = self._parse_property_accessor(name_token.lexeme, kind)
                accessor.private = is_private
                if accessor.name in seen_fields:
                    raise ParseError(
                        f"Property '{accessor.name}' conflicts with a field in class '{name_token.lexeme}'",
                        accessor.location,
                    )
                if accessor.name in seen_methods:
                    raise ParseError(
                        f"Property '{accessor.name}' conflicts with a method in class '{name_token.lexeme}'",
                        accessor.location,
                    )
                if kind == "get":
                    if accessor.name in seen_getters:
                        raise ParseError(
                            f"Duplicate getter '{accessor.name}' in class '{name_token.lexeme}'",
                            accessor.location,
                        )
                    seen_getters.add(accessor.name)
                    getters.append(accessor)
                else:
                    if accessor.name in seen_setters:
                        raise ParseError(
                            f"Duplicate setter '{accessor.name}' in class '{name_token.lexeme}'",
                            accessor.location,
                        )
                    seen_setters.add(accessor.name)
                    setters.append(accessor)
                continue
            if is_private:
                raise ParseError(
                    "'priv' before 'new' is invalid; mark individual fields with 'priv'",
                    priv_location,
                )
            if self._check(TokenType.NEW):
                if saw_new:
                    raise ParseError(
                        f"Class '{name_token.lexeme}' already has a 'new' field block",
                        self._peek().location,
                    )
                saw_new = True
                fields.extend(
                    self._parse_class_new_block(
                        name_token.lexeme,
                        seen_fields,
                        seen_methods,
                        seen_getters | seen_setters,
                    )
                )
                continue
            if self._is_name(self._peek()) and self._check_offset(1, TokenType.COLON):
                raise ParseError(
                    "Class fields must be declared inside 'new { ... }'",
                    self._peek().location,
                )
            unexpected = self._peek()
            raise ParseError(
                f"Unexpected token in class body: {unexpected.lexeme}",
                unexpected.location,
            )
        self._expect(TokenType.RIGHT_BRACE, "}")
        return ClassDeclaration(
            token.location,
            name_token.lexeme,
            fields,
            methods,
            implements,
            getters,
            setters,
        )

    def _parse_class_new_block(
        self,
        class_name: str,
        seen_fields: set[str],
        seen_methods: set[str],
        seen_properties: set[str] | None = None,
    ) -> list[ClassField]:
        property_names = seen_properties or set()
        self._expect(TokenType.NEW, "new")
        self._expect(TokenType.LEFT_BRACE, "{")
        fields: list[ClassField] = []
        while not self._check(TokenType.RIGHT_BRACE) and not self._check(TokenType.EOF):
            is_private = bool(self._match(TokenType.PRIV))
            field_token = self._expect_name_token("class field name")
            if field_token.lexeme in seen_fields:
                raise ParseError(
                    f"Duplicate field '{field_token.lexeme}' in class '{class_name}'",
                    field_token.location,
                )
            if field_token.lexeme in seen_methods:
                raise ParseError(
                    f"Field '{field_token.lexeme}' conflicts with a method in class '{class_name}'",
                    field_token.location,
                )
            if field_token.lexeme in property_names:
                raise ParseError(
                    f"Field '{field_token.lexeme}' conflicts with a property in class '{class_name}'",
                    field_token.location,
                )
            seen_fields.add(field_token.lexeme)
            self._expect(TokenType.COLON, ":")
            field_type = self._parse_type()
            if isinstance(field_type, TypeName) and field_type.name == "void":
                raise ParseError("Cannot use 'void' as a field type", field_token.location)
            default = None
            if self._match(TokenType.EQUAL):
                default = self.parse_expression()
            self._expect(TokenType.SEMICOLON, ";")
            fields.append(
                ClassField(
                    field_token.lexeme,
                    field_type,
                    field_token.location,
                    default,
                    private=is_private,
                )
            )
        self._expect(TokenType.RIGHT_BRACE, "}")
        return fields

    def _parse_method(self, class_name: str) -> FunctionDeclaration:
        fn_token = self._expect(TokenType.FN, "fn")
        name = self._expect_name("method name")
        self._expect(TokenType.LEFT_PAREN, "(")
        parameters = self._parse_parameters(receiver_class=class_name, allow_omit_this=True)
        self._expect(TokenType.RIGHT_PAREN, ")")
        return_type = None
        if self._match(TokenType.ARROW):
            return_type = self._parse_type()
        if self._match(TokenType.FAT_ARROW):
            body_expr = self.parse_expression()
            self._expect(TokenType.SEMICOLON, ";")
            return FunctionDeclaration(fn_token.location, name, parameters, body_expr, True, return_type)
        self._expect(TokenType.LEFT_BRACE, "{")
        body = self._parse_block_body()
        self._expect(TokenType.RIGHT_BRACE, "}")
        return FunctionDeclaration(fn_token.location, name, parameters, body, False, return_type)

    def _parse_property_accessor(self, class_name: str, kind: str) -> FunctionDeclaration:
        kw_token = self._advance()
        name = self._expect_name("getter name" if kind == "get" else "setter name")
        self._expect(TokenType.LEFT_PAREN, "(")
        parameters = self._parse_parameters(receiver_class=class_name, allow_omit_this=False)
        self._expect(TokenType.RIGHT_PAREN, ")")
        if not parameters or parameters[0].name != "this":
            raise ParseError(
                f"{kind} '{name}' must take 'this' as its first parameter",
                kw_token.location,
            )
        if kind == "get":
            if len(parameters) != 1:
                raise ParseError(
                    f"get '{name}' must take only 'this'",
                    kw_token.location,
                )
        else:
            if len(parameters) != 2:
                raise ParseError(
                    f"set '{name}' must take 'this' and exactly one value parameter",
                    kw_token.location,
                )
            if parameters[1].variadic:
                raise ParseError(
                    f"set '{name}' value parameter cannot be variadic",
                    kw_token.location,
                )
            if parameters[1].pattern is not None:
                raise ParseError(
                    f"set '{name}' value parameter cannot be a destructuring pattern",
                    kw_token.location,
                )
        return_type = None
        if self._match(TokenType.ARROW):
            return_type = self._parse_type()
            if kind == "set":
                raise ParseError(
                    f"set '{name}' cannot declare a return type",
                    kw_token.location,
                )
        if self._match(TokenType.FAT_ARROW):
            body_expr = self.parse_expression()
            self._expect(TokenType.SEMICOLON, ";")
            return FunctionDeclaration(kw_token.location, name, parameters, body_expr, True, return_type)
        self._expect(TokenType.LEFT_BRACE, "{")
        body = self._parse_block_body()
        self._expect(TokenType.RIGHT_BRACE, "}")
        return FunctionDeclaration(kw_token.location, name, parameters, body, False, return_type)

    def _is_property_keyword(self) -> bool:
        token = self._peek()
        return self._is_name(token) and token.lexeme in {"get", "set"}

    def parse_interface(self) -> InterfaceDeclaration:
        token = self._expect(TokenType.INTERFACE, "interface")
        name_token = self._expect_name_token("interface name")
        if name_token.lexeme in {"int", "float", "str", "bool", "dynamic", "list", "hash", "void"}:
            raise ParseError(f"Cannot redefine built-in type '{name_token.lexeme}'", name_token.location)
        self._expect(TokenType.LEFT_BRACE, "{")
        methods: list[InterfaceMethod] = []
        seen: set[str] = set()
        while not self._check(TokenType.RIGHT_BRACE) and not self._check(TokenType.EOF):
            method = self._parse_interface_method(name_token.lexeme)
            if method.name in seen:
                raise ParseError(
                    f"Duplicate method '{method.name}' in interface '{name_token.lexeme}'",
                    method.location,
                )
            seen.add(method.name)
            methods.append(method)
        self._expect(TokenType.RIGHT_BRACE, "}")
        return InterfaceDeclaration(token.location, name_token.lexeme, methods)

    def _parse_interface_method(self, interface_name: str) -> InterfaceMethod:
        fn_token = self._expect(TokenType.FN, "fn")
        name = self._expect_name("method name")
        self._expect(TokenType.LEFT_PAREN, "(")
        parameters = self._parse_parameters(receiver_class=interface_name)
        self._expect(TokenType.RIGHT_PAREN, ")")
        if not self._match(TokenType.ARROW):
            raise ParseError(
                "Interface methods must include a return type, e.g. fn name(this) -> str",
                self._peek().location,
            )
        return_type = self._parse_type()
        self._expect(TokenType.SEMICOLON, ";")
        return InterfaceMethod(name, parameters, return_type, fn_token.location)

    def parse_expression(self) -> Expression:
        return self.parse_logical_or()

    def _parse_rhs(self, parser) -> Expression:
        # The right-hand side keeps the caller's setting: construction is only off
        # directly before a block (`if x == y {`), see _parse_expression_before_block.
        return parser()

    def _parse_nested_expression(self) -> Expression:
        """Parse an expression inside (...), [...], {...}, call arguments or ${...}.

        A `{` cannot start a block there, so `Name { ... }` is class construction again.
        """
        previous = self._allow_class_construction
        self._allow_class_construction = True
        try:
            return self.parse_expression()
        finally:
            self._allow_class_construction = previous

    def parse_logical_or(self) -> Expression:
        expr = self.parse_logical_and()
        while self._check(TokenType.OR_OR):
            operator = self._advance()
            right = self._parse_rhs(self.parse_logical_and)
            expr = BinaryExpression(expr.location, expr, operator, right)
        return expr

    def parse_logical_and(self) -> Expression:
        expr = self.parse_equality()
        while self._check(TokenType.AND_AND):
            operator = self._advance()
            right = self._parse_rhs(self.parse_equality)
            expr = BinaryExpression(expr.location, expr, operator, right)
        return expr

    def parse_equality(self) -> Expression:
        expr = self.parse_comparison()
        while self._check(TokenType.EQUAL_EQUAL) or self._check(TokenType.BANG_EQUAL):
            operator = self._advance()
            right = self._parse_rhs(self.parse_comparison)
            expr = BinaryExpression(expr.location, expr, operator, right)
        return expr

    def parse_comparison(self) -> Expression:
        expr = self.parse_range()
        while self._check(TokenType.LESS, TokenType.GREATER, TokenType.LESS_EQUAL, TokenType.GREATER_EQUAL):
            operator = self._advance()
            right = self._parse_rhs(self.parse_range)
            expr = BinaryExpression(expr.location, expr, operator, right)
        return expr

    def parse_range(self) -> Expression:
        expr = self.parse_term()
        range_token = self._peek()
        if range_token.type not in (TokenType.DOT_DOT, TokenType.DOT_DOT_DOT):
            return expr
        inclusive = range_token.type == TokenType.DOT_DOT
        self._advance()
        end = self._parse_rhs(self.parse_term)
        if self._match(TokenType.BY):
            step = self._parse_rhs(self.parse_term)
        else:
            step = LiteralExpression(end.location, 1)
        return RangeExpression(expr.location, expr, end, step, inclusive)

    def parse_term(self) -> Expression:
        expr = self.parse_factor()
        while self._check(TokenType.PLUS, TokenType.MINUS):
            operator = self._advance()
            right = self._parse_rhs(self.parse_factor)
            expr = BinaryExpression(expr.location, expr, operator, right)
        return expr

    def parse_factor(self) -> Expression:
        expr = self.parse_unary()
        while self._check(TokenType.STAR, TokenType.SLASH, TokenType.PERCENT):
            operator = self._advance()
            right = self._parse_rhs(self.parse_unary)
            expr = BinaryExpression(expr.location, expr, operator, right)
        return expr

    def parse_unary(self) -> Expression:
        if self._check(TokenType.BANG, TokenType.MINUS):
            operator = self._advance()
            operand = self._parse_rhs(self.parse_unary)
            return UnaryExpression(operator.location, operator, operand)
        return self.parse_postfix()

    def parse_postfix(self) -> Expression:
        expr = self.parse_primary()
        while True:
            if self._match(TokenType.DOT):
                name_token = self._expect_name_token("method or member name")
                if self._match(TokenType.LEFT_PAREN):
                    args = self._parse_arg_list(f"'{name_token.lexeme}()' call")
                    member = MemberExpression(expr.location, expr, name_token.lexeme)
                    expr = CallExpression(expr.location, member, args)
                else:
                    expr = MemberExpression(expr.location, expr, name_token.lexeme)
                continue
            if self._check(TokenType.LEFT_BRACKET):
                prev = self._previous_non_comment()
                bracket = self._advance()
                if prev is not None and bracket.line > prev.line:
                    self._newline_postfix_line = bracket.line
                start: Expression | None = None
                end: Expression | None = None
                is_slice = False
                if self._match(TokenType.COLON):
                    is_slice = True
                else:
                    start = self._parse_nested_expression()
                    if self._match(TokenType.COLON):
                        is_slice = True
                if is_slice:
                    if not self._check(TokenType.RIGHT_BRACKET):
                        end = self._parse_nested_expression()
                    self._expect(TokenType.RIGHT_BRACKET, "]")
                    expr = SliceExpression(expr.location, expr, start, end)
                else:
                    self._expect(TokenType.RIGHT_BRACKET, "]")
                    assert start is not None
                    expr = IndexExpression(expr.location, expr, start)
                continue
            if self._check(TokenType.LEFT_PAREN):
                prev = self._previous_non_comment()
                paren = self._advance()
                if prev is not None and paren.line > prev.line:
                    self._newline_postfix_line = paren.line
                args = self._parse_arg_list("function call")
                expr = CallExpression(expr.location, expr, args)
                continue
            break
        return expr

    def parse_primary(self) -> Expression:
        token = self._peek()
        if token.type == TokenType.INTEGER:
            self._advance()
            return LiteralExpression(token.location, self._number_literal_value(token))
        if token.type == TokenType.FLOAT:
            self._advance()
            return LiteralExpression(token.location, self._number_literal_value(token))
        if token.type == TokenType.TRUE:
            self._advance()
            return LiteralExpression(token.location, True)
        if token.type == TokenType.FALSE:
            self._advance()
            return LiteralExpression(token.location, False)
        if token.type == TokenType.NULL:
            self._advance()
            return LiteralExpression(token.location, None)
        if token.type == TokenType.STRING:
            return self._parse_string_or_interpolation()
        if token.type == TokenType.INTERPOLATION_START:
            return self._parse_string_or_interpolation()
        if token.type == TokenType.FN:
            return self._parse_lambda()
        if self._is_name(token) or token.type == TokenType.TYPE_KW:
            self._advance()
            if self._check(TokenType.LEFT_BRACE) and self._looks_like_class_construction():
                return self._parse_class_construction(token.location, token.lexeme)
            return VariableExpression(token.location, token.lexeme)
        if token.type == TokenType.LEFT_PAREN:
            self._advance()
            expr = self._parse_nested_expression()
            self._expect(TokenType.RIGHT_PAREN, ")")
            return expr
        if token.type == TokenType.IF:
            return self._parse_if_expression()
        if token.type == TokenType.LEFT_BRACKET:
            return self._parse_list()
        if token.type == TokenType.LEFT_BRACE:
            return self._parse_hash()
        raise ParseError(self._unexpected_message(token), token.location)

    def _parse_if_expression(self) -> IfExpression:
        token = self._expect(TokenType.IF, "if")
        condition = self._parse_expression_before_block()
        self._expect(TokenType.LEFT_BRACE, "{")
        then_branch = self._parse_nested_expression()
        self._expect(TokenType.RIGHT_BRACE, "}")
        if not self._match(TokenType.ELSE):
            raise ParseError(
                "if expression requires an else branch",
                token.location,
                help_text="Write if cond { expr } else { expr }. Use a statement if when there is no else value.",
            )
        if self._check(TokenType.IF):
            else_branch: Expression = self._parse_if_expression()
        else:
            self._expect(TokenType.LEFT_BRACE, "{")
            else_branch = self._parse_nested_expression()
            self._expect(TokenType.RIGHT_BRACE, "}")
        return IfExpression(token.location, condition, then_branch, else_branch)

    def _parse_string_or_interpolation(self) -> Expression:
        token = self._peek()
        if token.type == TokenType.STRING:
            first = self._advance()
            if not self._check(TokenType.INTERPOLATION_START):
                return StringLiteralExpression(first.location, first.lexeme)
            parts: list[Expression] = [StringLiteralExpression(first.location, first.lexeme)]
        elif token.type == TokenType.INTERPOLATION_START:
            parts = [StringLiteralExpression(token.location, "")]
        else:
            raise ParseError("Expected string", token.location)

        while self._match(TokenType.INTERPOLATION_START):
            parts.append(self._parse_nested_expression())
            self._expect(TokenType.INTERPOLATION_END, "}")
            if self._check(TokenType.STRING):
                text = self._advance()
                parts.append(StringLiteralExpression(text.location, text.lexeme))
        return StringInterpolation(parts[0].location, parts)

    def _comma_or_close(self, closing: TokenType, text: str) -> None:
        """Separator rule for delimited lists: a comma, unless the closing delimiter follows."""
        if self._match(TokenType.COMMA):
            return
        if self._check(closing) or self._check(TokenType.EOF):
            return
        token = self._peek()
        raise ParseError(f"Expected ',' or '{text}', got '{token.lexeme}'", token.location)

    def _parse_list(self) -> ListLiteral:
        token = self._expect(TokenType.LEFT_BRACKET, "[")
        elements: list[Expression] = []
        while not self._check(TokenType.RIGHT_BRACKET) and not self._check(TokenType.EOF):
            if self._check(TokenType.SEMICOLON):
                raise ParseError("Found ';' inside a list — you may be missing a closing ']'.", self._peek().location)
            elements.append(self._parse_nested_expression())
            self._comma_or_close(TokenType.RIGHT_BRACKET, "]")
        self._expect(TokenType.RIGHT_BRACKET, "]")
        return ListLiteral(token.location, elements)

    def _parse_hash(self) -> HashLiteral:
        token = self._expect(TokenType.LEFT_BRACE, "{")
        pairs: list[HashPair] = []
        while not self._check(TokenType.RIGHT_BRACE) and not self._check(TokenType.EOF):
            key_tok = self._peek()
            if key_tok.type == TokenType.SEMICOLON:
                raise ParseError("Found ';' inside a hash — you may be missing a closing '}'.", key_tok.location)
            if key_tok.type == TokenType.STRING:
                key = self._advance().lexeme
            elif self._is_name(key_tok) or key_tok.type == TokenType.TYPE_KW:
                key = self._advance().lexeme
            else:
                raise ParseError(f"Hash keys must be strings or identifiers, but got '{key_tok.lexeme}'.", key_tok.location)
            self._expect(TokenType.COLON, ":")
            value = self._parse_nested_expression()
            pairs.append(HashPair(key, value, key_tok.location))
            self._comma_or_close(TokenType.RIGHT_BRACE, "}")
        self._expect(TokenType.RIGHT_BRACE, "}")
        return HashLiteral(token.location, pairs)

    def _parse_class_construction(self, location: SourceLocation, class_name: str) -> ClassConstruction:
        self._expect(TokenType.LEFT_BRACE, "{")
        fields: list[tuple[str, Expression]] = []
        seen: set[str] = set()
        while not self._check(TokenType.RIGHT_BRACE) and not self._check(TokenType.EOF):
            if self._check(TokenType.SEMICOLON):
                raise ParseError(
                    "Found ';' inside a class construction — you may be missing a closing '}'.",
                    self._peek().location,
                )
            field_token = self._expect_name_token("class field name")
            if field_token.lexeme in seen:
                raise ParseError(
                    f"Duplicate field '{field_token.lexeme}' in construction of '{class_name}'",
                    field_token.location,
                )
            seen.add(field_token.lexeme)
            self._expect(TokenType.COLON, ":")
            value = self._parse_nested_expression()
            fields.append((field_token.lexeme, value))
            self._comma_or_close(TokenType.RIGHT_BRACE, "}")
        self._expect(TokenType.RIGHT_BRACE, "}")
        return ClassConstruction(location, class_name, fields)

    def _looks_like_class_construction(self) -> bool:
        """True when `Name { ... }` is field construction, not an `if`/`while`/`foreach` body."""
        if not self._allow_class_construction or not self._check(TokenType.LEFT_BRACE):
            return False
        # Peek inside the braces without consuming.
        inner = self._peek_offset(1)
        if inner is None:
            return False
        if inner.type == TokenType.RIGHT_BRACE:
            return True
        if self._is_name(inner) or inner.type == TokenType.TYPE_KW:
            colon = self._peek_offset(2)
            return colon is not None and colon.type == TokenType.COLON
        return False

    def _parse_arg_list(self, context: str) -> list[Argument]:
        args: list[Argument] = []
        seen_keyword = False
        while not self._check(TokenType.RIGHT_PAREN) and not self._check(TokenType.EOF):
            token = self._peek()
            if token.type == TokenType.SEMICOLON:
                raise ParseError(f"Found ';' inside a {context} — you may be missing a closing ')'.", token.location)
            if self._is_name(token) and self._check_offset(1, TokenType.COLON):
                seen_keyword = True
                name = self._advance().lexeme
                self._advance()
                value = self._parse_nested_expression()
                args.append(Argument(value, token.location, name))
            else:
                if seen_keyword:
                    raise ParseError(f"Positional arguments cannot appear after keyword arguments in a {context}.", token.location)
                value = self._parse_nested_expression()
                args.append(Argument(value, token.location))
            self._comma_or_close(TokenType.RIGHT_PAREN, ")")
        self._expect(TokenType.RIGHT_PAREN, ")")
        return args

    def _parse_type(self) -> TypeAnnotation:
        left = self._parse_type_atom()
        if not self._check(TokenType.PIPE):
            return left
        members = [left]
        while self._match(TokenType.PIPE):
            members.append(self._parse_type_atom())
        return UnionType(left.location, members)

    def _parse_type_atom(self) -> TypeAnnotation:
        token = self._peek()
        if token.type == TokenType.FN:
            return self._parse_function_type()
        if token.type == TokenType.EXACT:
            self._advance()
            if not self._check(TokenType.LEFT_BRACE):
                raise ParseError(
                    "Expected '{' after exact",
                    self._peek().location,
                    help_text="Write exact { id: int, name: str }.",
                )
            return self._parse_object_type(exact=True)
        if token.type == TokenType.LEFT_BRACE:
            return self._parse_object_type()
        if token.type == TokenType.TYPE:
            self._advance()
            return TypeName(token.location, token.lexeme)
        if self._is_name(token):
            self._advance()
            return TypeName(token.location, token.lexeme)
        raise ParseError("Expected type", token.location)

    def _parse_function_type(self) -> FunctionType:
        fn_token = self._expect(TokenType.FN, "fn")
        self._expect(TokenType.LEFT_PAREN, "(")
        param_types: list[TypeAnnotation] = []
        variadic = False
        while not self._check(TokenType.RIGHT_PAREN) and not self._check(TokenType.EOF):
            if variadic:
                raise ParseError("Variadic type must be the last parameter type", self._peek().location)
            if self._is_name(self._peek()) and self._check_offset(1, TokenType.COLON):
                raise ParseError(
                    "Function types use parameter types only, e.g. fn(int) -> int",
                    self._peek().location,
                    help_text="Write fn(int, str) -> int, not fn(x: int, y: str) -> int.",
                )
            param_type = self._parse_type()
            if self._match(TokenType.DOT_DOT_DOT):
                variadic = True
            param_types.append(param_type)
            self._comma_or_close(TokenType.RIGHT_PAREN, ")")
        self._expect(TokenType.RIGHT_PAREN, ")")
        if not self._match(TokenType.ARROW):
            raise ParseError(
                "Function type must include a return type, e.g. fn(int) -> int",
                self._peek().location,
            )
        return_type = self._parse_type()
        return FunctionType(fn_token.location, param_types, return_type, variadic)

    def _parse_lambda(self) -> LambdaExpression:
        fn_token = self._expect(TokenType.FN, "fn")
        self._expect(TokenType.LEFT_PAREN, "(")
        parameters = self._parse_parameters()
        self._expect(TokenType.RIGHT_PAREN, ")")
        return_type = None
        if self._match(TokenType.ARROW):
            return_type = self._parse_type()
        if self._match(TokenType.FAT_ARROW):
            body_expr = self.parse_expression()
            return LambdaExpression(fn_token.location, parameters, body_expr, True, return_type)
        self._expect(TokenType.LEFT_BRACE, "{")
        body = self._parse_block_body()
        self._expect(TokenType.RIGHT_BRACE, "}")
        return LambdaExpression(fn_token.location, parameters, body, False, return_type)

    def _parse_parameters(
        self,
        *,
        receiver_class: str | None = None,
        allow_omit_this: bool = False,
    ) -> list[Parameter]:
        parameters: list[Parameter] = []
        while not self._check(TokenType.RIGHT_PAREN) and not self._check(TokenType.EOF):
            is_const = bool(self._match(TokenType.CONST))
            if self._check(TokenType.LEFT_BRACKET, TokenType.LEFT_BRACE):
                if receiver_class is not None and not parameters and not allow_omit_this:
                    raise ParseError(
                        "Class methods must start with an untyped 'this' parameter",
                        self._peek().location,
                        help_text="Write fn name(this, ...) { ... }.",
                    )
                pattern = self._parse_pattern(require_types=True)
                if self._check(TokenType.DOT_DOT_DOT):
                    raise ParseError(
                        "A destructuring parameter cannot itself be variadic; put rest inside a list pattern",
                        self._peek().location,
                    )
                if self._check(TokenType.EQUAL):
                    raise ParseError(
                        "Destructuring parameters cannot have defaults",
                        self._peek().location,
                    )
                container = pattern_container_type(pattern)
                param_type = TypeName(pattern.location, container)
                parameters.append(
                    Parameter(
                        f"#{len(parameters)}",
                        param_type,
                        pattern.location,
                        None,
                        False,
                        pattern,
                        is_const,
                    )
                )
                self._comma_or_close(TokenType.RIGHT_PAREN, ")")
                continue
            param_token = self._expect_name_token("parameter name")
            if receiver_class is not None and not parameters and param_token.lexeme == "this":
                if is_const:
                    raise ParseError(
                        "Receiver parameter 'this' cannot be const",
                        param_token.location,
                    )
                if self._check(TokenType.COLON):
                    raise ParseError(
                        "Do not annotate 'this'; it is implicitly the enclosing class",
                        self._peek().location,
                        help_text=f"Write fn name(this, ...) not fn name(this: {receiver_class}, ...).",
                    )
                if self._check(TokenType.DOT_DOT_DOT):
                    raise ParseError("Receiver parameter 'this' cannot be variadic", self._peek().location)
                if self._check(TokenType.EQUAL):
                    raise ParseError("Receiver parameter 'this' cannot have a default", self._peek().location)
                parameters.append(
                    Parameter(
                        "this",
                        TypeName(param_token.location, receiver_class),
                        param_token.location,
                    )
                )
                self._comma_or_close(TokenType.RIGHT_PAREN, ")")
                continue
            if receiver_class is not None and not parameters and not allow_omit_this:
                raise ParseError(
                    "Class methods must start with an untyped 'this' parameter",
                    param_token.location,
                    help_text="Write fn name(this, ...) { ... }.",
                )
            self._expect(TokenType.COLON, ":")
            param_type = self._parse_type()
            variadic = bool(self._match(TokenType.DOT_DOT_DOT))
            default = None
            if self._match(TokenType.EQUAL):
                if variadic:
                    raise ParseError(
                        "Variadic parameter cannot have a default; omitted args become an empty list",
                        param_token.location,
                    )
                default = self.parse_expression()
            parameters.append(
                Parameter(
                    param_token.lexeme,
                    param_type,
                    param_token.location,
                    default,
                    variadic,
                    None,
                    is_const,
                )
            )
            self._comma_or_close(TokenType.RIGHT_PAREN, ")")
        if (
            receiver_class is not None
            and not allow_omit_this
            and (not parameters or parameters[0].name != "this")
        ):
            raise ParseError(
                "Class methods must start with an untyped 'this' parameter",
                self._peek().location,
                help_text="Write fn name(this, ...) { ... }.",
            )
        self._validate_parameters(parameters)
        return parameters

    def _validate_parameters(self, parameters: list[Parameter]) -> None:
        seen_default = False
        for index, parameter in enumerate(parameters):
            if parameter.variadic:
                if index != len(parameters) - 1:
                    raise ParseError("Variadic parameter must be last", parameter.location)
                continue
            if parameter.default is not None:
                seen_default = True
            elif seen_default:
                raise ParseError(
                    "Parameter without a default cannot follow a default parameter",
                    parameter.location,
                    help_text="Put default parameters last, immediately before a variadic parameter if there is one.",
                )

    def _parse_destructure_statement(
        self,
        *,
        const: bool,
        location: SourceLocation | None = None,
    ) -> DestructureDeclaration | DestructureAssignment:
        pattern = self._parse_pattern(require_types=True if const else None)
        names = iter_name_patterns(pattern)
        typed = bool(names) and all(name.declared_type is not None for name in names)
        untyped = all(name.declared_type is None for name in names)
        if names and not typed and not untyped:
            raise ParseError(
                "Destructuring types must be present on every name or omitted on every name",
                pattern.location,
                help_text="Write [a: int, b: int] = pair; or [a, b] = pair; — do not mix.",
            )
        if const and not typed:
            raise ParseError(
                "const destructuring requires types on each name",
                pattern.location,
                help_text="Write const [a: int, b: int] = pair;",
            )
        if not self._match(TokenType.EQUAL):
            if const:
                raise ParseError(
                    "const destructuring must be initialized",
                    pattern.location,
                    help_text="Write const [a: int, b: int] = expr;",
                )
            raise ParseError("Expected '=' after destructuring pattern", self._peek().location)
        value = self.parse_expression()
        self._expect(TokenType.SEMICOLON, ";")
        loc = location or pattern.location
        if const or typed:
            return DestructureDeclaration(loc, pattern, value, const)
        return DestructureAssignment(loc, pattern, value)

    def _parse_pattern(self, require_types: bool | None) -> Pattern:
        if self._check(TokenType.LEFT_BRACKET):
            return self._parse_list_pattern(require_types)
        if self._check(TokenType.LEFT_BRACE):
            return self._parse_hash_pattern(require_types)
        raise ParseError("Expected a list or hash destructuring pattern", self._peek().location)

    def _parse_list_pattern(self, require_types: bool | None) -> ListPattern:
        token = self._expect(TokenType.LEFT_BRACKET, "[")
        elements: list[Pattern] = []
        while not self._check(TokenType.RIGHT_BRACKET) and not self._check(TokenType.EOF):
            if self._check(TokenType.SEMICOLON):
                raise ParseError("Found ';' inside a list pattern — you may be missing a closing ']'.", self._peek().location)
            element = self._parse_pattern_element(require_types)
            elements.append(element)
            self._comma_or_close(TokenType.RIGHT_BRACKET, "]")
        self._expect(TokenType.RIGHT_BRACKET, "]")
        for index, element in enumerate(elements):
            if isinstance(element, NamePattern) and element.rest and index != len(elements) - 1:
                raise ParseError(
                    "Rest element must be last in a list pattern",
                    element.location,
                    help_text="Write [head: int, rest: int...] = xs;",
                )
        return ListPattern(token.location, elements)

    def _parse_hash_pattern(self, require_types: bool | None) -> HashPattern:
        token = self._expect(TokenType.LEFT_BRACE, "{")
        fields: list[NamePattern] = []
        while not self._check(TokenType.RIGHT_BRACE) and not self._check(TokenType.EOF):
            if self._check(TokenType.SEMICOLON):
                raise ParseError("Found ';' inside a hash pattern — you may be missing a closing '}'.", self._peek().location)
            field = self._parse_hash_field_pattern(require_types)
            fields.append(field)
            self._comma_or_close(TokenType.RIGHT_BRACE, "}")
        self._expect(TokenType.RIGHT_BRACE, "}")
        for index, field in enumerate(fields):
            if field.rest and index != len(fields) - 1:
                raise ParseError(
                    "Rest element must be last in a hash pattern",
                    field.location,
                    help_text="Write { id: int, rest: dynamic... } = user;",
                )
        return HashPattern(token.location, fields)

    def _parse_hash_field_pattern(self, require_types: bool | None) -> NamePattern:
        key_token = self._expect_name_token("hash key")
        key = key_token.lexeme
        binding = key
        renamed = False
        if self._match(TokenType.AS):
            binding = self._expect_name("binding name")
            renamed = True
        declared_type = None
        if self._match(TokenType.COLON):
            if require_types is False:
                raise ParseError(
                    "Types are not allowed in destructuring assignment",
                    key_token.location,
                    help_text="Write { id as userId } = user; after the names are already declared.",
                )
            declared_type = self._parse_type()
            if isinstance(declared_type, TypeName) and declared_type.name == "void":
                raise ParseError("Cannot use 'void' as a variable type", key_token.location)
        elif require_types is True:
            raise ParseError(
                "Destructuring declarations require a type on each name",
                key_token.location,
                help_text="Write { id as userId: int } = user;",
            )
        rest = bool(self._match(TokenType.DOT_DOT_DOT))
        if rest and renamed:
            raise ParseError(
                "Hash rest cannot use 'as' rename",
                key_token.location,
                help_text="Write { id: int, extras: dynamic... } = user;",
            )
        if rest:
            return NamePattern(
                key_token.location,
                binding,
                declared_type,
                True,
                None,
                "hash",
            )
        rename_key = None if binding == key else key
        return NamePattern(key_token.location, binding, declared_type, False, rename_key, None)

    def _parse_pattern_element(self, require_types: bool | None) -> Pattern:
        if self._check(TokenType.LEFT_BRACKET):
            return self._parse_list_pattern(require_types)
        if self._check(TokenType.LEFT_BRACE):
            return self._parse_hash_pattern(require_types)
        return self._parse_name_pattern(require_types)

    def _parse_name_pattern(self, require_types: bool | None) -> NamePattern:
        name_token = self._expect_name_token("destructuring name")
        declared_type = None
        if self._match(TokenType.COLON):
            if require_types is False:
                raise ParseError(
                    "Types are not allowed in destructuring assignment",
                    name_token.location,
                    help_text="Write [a, b] = pair; after the names are already declared.",
                )
            declared_type = self._parse_type()
            if isinstance(declared_type, TypeName) and declared_type.name == "void":
                raise ParseError("Cannot use 'void' as a variable type", name_token.location)
        elif require_types is True:
            raise ParseError(
                "Destructuring declarations require a type on each name",
                name_token.location,
                help_text="Write [a: int, b: int] = pair;",
            )
        rest = bool(self._match(TokenType.DOT_DOT_DOT))
        return NamePattern(
            name_token.location,
            name_token.lexeme,
            declared_type,
            rest,
            None,
            "list" if rest else None,
        )

    def _pattern_then_equal(self) -> bool:
        saved = self.pos
        brackets = 0
        braces = 0
        parens = 0
        started = False
        while True:
            token = self._peek()
            if token.type == TokenType.EOF:
                self.pos = saved
                return False
            if token.type == TokenType.LEFT_BRACKET:
                brackets += 1
            elif token.type == TokenType.RIGHT_BRACKET:
                brackets -= 1
            elif token.type == TokenType.LEFT_BRACE:
                braces += 1
            elif token.type == TokenType.RIGHT_BRACE:
                braces -= 1
            elif token.type == TokenType.LEFT_PAREN:
                parens += 1
            elif token.type == TokenType.RIGHT_PAREN:
                parens -= 1
            self._advance()
            started = True
            if started and brackets <= 0 and braces <= 0 and parens <= 0:
                break
        result = self._check(TokenType.EQUAL)
        self.pos = saved
        return result

    def _parse_object_type(self, *, exact: bool = False) -> ObjectType:
        token = self._expect(TokenType.LEFT_BRACE, "{")
        fields: dict[str, TypeAnnotation] = {}
        while not self._check(TokenType.RIGHT_BRACE) and not self._check(TokenType.EOF):
            field_token = self._expect_name_token("object type field name")
            self._expect(TokenType.COLON, ":")
            fields[field_token.lexeme] = self._parse_type()
            self._comma_or_close(TokenType.RIGHT_BRACE, "}")
        self._expect(TokenType.RIGHT_BRACE, "}")
        return ObjectType(token.location, fields, exact)

    def _parse_block_body(self) -> list[Statement]:
        body: list[Statement] = []
        while not self._check(TokenType.RIGHT_BRACE) and not self._check(TokenType.EOF):
            body.append(self.parse_statement())
        return body

    def _peek(self) -> Token:
        self._skip_comments()
        return self.tokens[self.pos]

    def _peek_offset(self, offset: int) -> Token | None:
        index = self.pos
        seen = 0
        while index < len(self.tokens):
            token = self.tokens[index]
            if token.type == TokenType.COMMENT:
                index += 1
                continue
            if seen == offset:
                return token
            seen += 1
            index += 1
        return None

    def _skip_comments(self) -> None:
        while self.pos < len(self.tokens) and self.tokens[self.pos].type == TokenType.COMMENT:
            self.pos += 1

    def _advance(self) -> Token:
        token = self._peek()
        if token.type != TokenType.EOF:
            self.pos += 1
        return token

    def _check(self, *types: TokenType) -> bool:
        return self._peek().type in types

    def _check_offset(self, offset: int, type_: TokenType) -> bool:
        token = self._peek_offset(offset)
        return token is not None and token.type == type_

    def _match(self, *types: TokenType) -> bool:
        if self._check(*types):
            self._advance()
            return True
        return False

    def _asi_inserts_semicolon(self) -> bool:
        """True when `;` may be omitted: at `}` / EOF, or the next token is on a new line."""
        token = self._peek()
        if token.type in (TokenType.RIGHT_BRACE, TokenType.EOF):
            return True
        prev = self._previous_non_comment()
        return prev is not None and token.line > prev.line

    def _expect_semicolon(self) -> Token | None:
        """Require `;`, or accept ASI when a newline ended the statement / at `}` / EOF."""
        token = self._peek()
        if token.type == TokenType.SEMICOLON:
            return self._advance()
        if self._asi_inserts_semicolon():
            return None
        help_text = "You may be missing a semicolon ';' at the end of the previous statement."
        if self._newline_postfix_line == token.line:
            help_text = (
                "A line starting with '[' or '(' continues the previous expression as indexing or a call. "
                "Add ';' at the end of the previous line to start a new statement."
            )
        previous = self._previous_non_comment()
        held_test = (
            token.lexeme == "test"
            or (token.type == TokenType.IDENTIFIER and token.lexeme == "test")
            or (
                previous is not None
                and previous.lexeme == "test"
                and token.type == TokenType.STRING
            )
        )
        if held_test:
            help_text = (
                "The 'test \"name\" { }' form is not supported. "
                "Use elang test with *_test.echo files and functions named fn testName() { }."
            )
        if token.type == TokenType.EOF:
            raise ParseError("Expected ;, got end of input", token.location, help_text=help_text, code="E0001")
        raise ParseError(f"Expected ;, got '{token.lexeme}'", token.location, help_text=help_text, code="E0001")

    def _previous_non_comment(self) -> Token | None:
        index = self.pos - 1
        while index >= 0:
            token = self.tokens[index]
            if token.type != TokenType.COMMENT:
                return token
            index -= 1
        return None

    def _expect(self, type_: TokenType, lexeme: str) -> Token:
        if type_ == TokenType.SEMICOLON:
            token = self._expect_semicolon()
            if token is not None:
                return token
            # Synthetic semicolon for callers that only need the side effect.
            peek = self._peek()
            return Token(TokenType.SEMICOLON, ";", peek.line, peek.column, peek.filename)
        token = self._peek()
        if token.type != type_:
            if token.type == TokenType.EOF:
                opener = self._unmatched_opener(type_)
                if opener is not None:
                    raise ParseError(
                        f"'{opener.lexeme}' was never closed",
                        opener.location,
                        help_text=f"Expected closing '{lexeme}' before end of input.",
                    )
                raise ParseError(f"Expected {lexeme}, got end of input", token.location)
            help_text = None
            if type_ in (TokenType.RIGHT_BRACKET, TokenType.RIGHT_PAREN) and self._newline_postfix_line == token.line:
                help_text = (
                    "A line starting with '[' or '(' continues the previous expression as indexing or a call. "
                    "Add ';' at the end of the previous line to start a new statement."
                )
            if type_ == TokenType.LEFT_BRACE:
                if token.type == TokenType.EQUAL:
                    help_text = "Use '==' to compare. A single '=' is assignment."
                else:
                    help_text = (
                        "A block opening '{' is missing. "
                        "Check function, if/else, while, for, or foreach headers."
                    )
            elif type_ == TokenType.COLON:
                help_text = "Loop variables must include a type, e.g. 'foreach item: dynamic in items { ... }'."
            raise ParseError(f"Expected {lexeme}, got '{token.lexeme}'", token.location, help_text=help_text)
        return self._advance()

    def _unmatched_opener(self, closer_type: TokenType) -> Token | None:
        """Return the opener that the expected closer would finish, if any."""
        want = {
            TokenType.RIGHT_BRACE: TokenType.LEFT_BRACE,
            TokenType.RIGHT_PAREN: TokenType.LEFT_PAREN,
            TokenType.RIGHT_BRACKET: TokenType.LEFT_BRACKET,
        }.get(closer_type)
        if want is None:
            return None
        stack: list[Token] = []
        pairs = {
            TokenType.LEFT_BRACE: TokenType.RIGHT_BRACE,
            TokenType.LEFT_PAREN: TokenType.RIGHT_PAREN,
            TokenType.LEFT_BRACKET: TokenType.RIGHT_BRACKET,
        }
        closers = {
            TokenType.RIGHT_BRACE: TokenType.LEFT_BRACE,
            TokenType.RIGHT_PAREN: TokenType.LEFT_PAREN,
            TokenType.RIGHT_BRACKET: TokenType.LEFT_BRACKET,
        }
        for index in range(self.pos):
            token = self.tokens[index]
            if token.type in pairs:
                stack.append(token)
            elif token.type in closers:
                if stack and stack[-1].type == closers[token.type]:
                    stack.pop()
        for token in reversed(stack):
            if token.type == want:
                return token
        return None

    def _is_name(self, token: Token) -> bool:
        return token.type in (TokenType.IDENTIFIER, TokenType.TYPE)

    def _expect_name(self, expected: str) -> str:
        return self._expect_name_token(expected).lexeme

    def _expect_name_token(self, expected: str) -> Token:
        token = self._peek()
        if not self._is_name(token) and token.type != TokenType.TYPE_KW:
            raise ParseError(f"Expected {expected}, got '{token.lexeme}'", token.location)
        return self._advance()

    def _number_literal_value(self, token: Token) -> object:
        try:
            if token.type == TokenType.INTEGER:
                return int(token.lexeme)
            return float(token.lexeme)
        except ValueError as exc:
            # Python 3.11+ rejects int() of 4300+ digit strings (CVE-2020-10735).
            # CLI / loader / LSP only catch EchoError, so this must not leak.
            kind = "Integer" if token.type == TokenType.INTEGER else "Number"
            raise ParseError(
                f"{kind} literal is too large",
                token.location,
                code="E1101",
            ) from exc

    def _location(self, token: Token) -> SourceLocation:
        return token.location

    def _unexpected_message(self, token: Token) -> str:
        if token.type == TokenType.EOF:
            return "Unexpected end of file."
        if token.type == TokenType.INTERPOLATION_START:
            return "Found '${' outside a string. Did you forget the opening '\"'?"
        if token.type == TokenType.INTERPOLATION_END:
            return "Found '}' outside a string interpolation."
        if token.lexeme == ";":
            return "Unexpected ';' here — check for an extra semicolon."
        return f"Unexpected '{token.lexeme}' in expression."
