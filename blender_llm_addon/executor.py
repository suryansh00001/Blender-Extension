"""
Code Executor for Blender LLM Assistant
Validates and safely executes AI-generated Blender Python code.
Author: Suryansh (https://github.com/suryansh00001)"""

import re
import ast
from typing import Any, Set, Dict
import bpy
from . import config


# ============================================================================
# Custom Exceptions
# ============================================================================

class CodeValidationError(Exception):
    """Raised when code validation fails due to security or syntax issues"""
    pass


class CodeExecutionError(Exception):
    """Raised when code execution fails at runtime"""
    pass


# ============================================================================
# Security Configuration
# ============================================================================

# Blocked imports - these modules provide OS/file/network access
BLOCKED_IMPORTS = {
    'os', 'sys', 'subprocess', 'shutil', 'pathlib',
    'socket', 'urllib', 'requests', 'http', 'ftplib',
    'smtplib', 'email', 'json', 'pickle', 'shelve',
    'io', 'tempfile', 'glob', 'shlex', 'platform',
    'ctypes', 'importlib', '__builtin__', 'builtins',
    'nt', 'posix', 'pwd', 'grp', 'resource',
    'multiprocessing', 'threading', 'asyncio',
}

# Blocked built-in functions
BLOCKED_BUILTINS = {
    'eval', 'exec', 'compile',
    'open', 'input', 'breakpoint',
}

# Allowed imports - explicitly safe modules
ALLOWED_IMPORTS = {
    'bpy', 'math', 'mathutils', 'bmesh',
    'bpy_extras', 'gpu', 'gpu_extras',
    'mathutils.geometry', 'mathutils.bvhtree',
    'mathutils.kdtree', 'mathutils.noise',
}

# Dangerous attribute access patterns
DANGEROUS_PATTERNS = [
    r'__.*__',  # Dunder methods (except in safe contexts)
    r'\.system\(',  # System calls
    r'\.popen\(',  # Process execution
    r'\.spawn\(',  # Process spawning
]


# ============================================================================
# Code Validation
# ============================================================================

def validate_code(code: str) -> None:
    """
    Validate code for security issues before execution.
    
    Args:
        code: Python code string to validate
        
    Raises:
        CodeValidationError: If code contains unsafe operations
    """
    if not code or not code.strip():
        raise CodeValidationError("Code is empty")
    
    # Check for dangerous patterns using regex
    _check_dangerous_patterns(code)
    
    # Parse and analyze AST
    try:
        tree = ast.parse(code)
    except SyntaxError as e:
        raise CodeValidationError(f"Syntax error: {e.msg} at line {e.lineno}")
    
    # Analyze AST for unsafe operations
    _analyze_ast(tree, code)
    
    if config.get_debug():
        print(f"[DEBUG] Code validation passed ({len(code)} chars)")


def _check_dangerous_patterns(code: str) -> None:
    """
    Check for dangerous patterns using regex.
    
    Args:
        code: Python code string
        
    Raises:
        CodeValidationError: If dangerous patterns found
    """
    for pattern in DANGEROUS_PATTERNS:
        matches = re.findall(pattern, code)
        if matches:
            # Filter out safe dunder usage (like __init__, __name__ in safe contexts)
            if pattern == r'__.*__':
                # Allow common safe dunders
                safe_dunders = {'__name__', '__doc__', '__init__', '__str__', '__repr__'}
                unsafe = [m for m in matches if m not in safe_dunders]
                if unsafe:
                    raise CodeValidationError(
                        f"Unsafe dunder method access detected: {unsafe[0]}"
                    )
            else:
                raise CodeValidationError(
                    f"Dangerous pattern detected: {matches[0]}"
                )


def _get_attribute_chain(node: ast.Attribute) -> list:
    """
    Extract the full attribute chain from an AST node.
    
    For example, for 'bpy.data.objects.remove', returns ['bpy', 'data', 'objects', 'remove']
    
    Args:
        node: AST Attribute node
        
    Returns:
        List of attribute names in the chain, or empty list if unable to extract
    """
    chain = []
    current = node
    
    # Walk up the attribute chain
    while isinstance(current, ast.Attribute):
        chain.insert(0, current.attr)
        current = current.value
    
    # Add the base name if it's a Name node
    if isinstance(current, ast.Name):
        chain.insert(0, current.id)
    
    return chain


def _analyze_ast(tree: ast.AST, code: str) -> None:
    """
    Analyze AST for unsafe operations.
    
    Args:
        tree: Parsed AST
        code: Original code string (for line extraction)
        
    Raises:
        CodeValidationError: If unsafe operations found
    """
    for node in ast.walk(tree):
        # Check imports
        if isinstance(node, ast.Import):
            for alias in node.names:
                _check_import(alias.name, node.lineno, code)
        
        elif isinstance(node, ast.ImportFrom):
            module = node.module or ''
            _check_import(module, node.lineno, code)
        
        # Check function calls to blocked builtins
        elif isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name):
                func_name = node.func.id
                if func_name in BLOCKED_BUILTINS:
                    raise CodeValidationError(
                        f"Blocked built-in function '{func_name}' at line {node.lineno}"
                    )
        
        # Check attribute access for dangerous operations
        elif isinstance(node, ast.Attribute):
            attr_name = node.attr
            
            # Block specific dangerous attributes
            dangerous_attrs = {
                'system', 'popen', 'spawn', 'fork', 'exec',
                'execl', 'execv', 'kill', 'rmdir',
                'unlink', 'mkdir', 'makedirs', 'chdir',
            }
            
            # Special handling for 'remove' - it's safe in Blender contexts but dangerous in OS contexts
            if attr_name == 'remove':
                # Get the full attribute chain to determine context
                # e.g., bpy.data.objects.remove -> ['bpy', 'data', 'objects', 'remove']
                attr_chain = _get_attribute_chain(node)
                
                # Allow .remove() only in safe Blender API contexts
                if attr_chain and attr_chain[0] in ('bpy', 'bmesh', 'mathutils', 'gpu'):
                    # Safe Blender context - allow it
                    pass
                else:
                    # Potentially unsafe context (os.path.remove, etc.) - block it
                    raise CodeValidationError(
                        f"Blocked attribute access '{attr_name}' at line {node.lineno} "
                        f"(use an explicit Blender API path, such as "
                        f"bpy.data.objects.remove(obj, do_unlink=True); "
                        f"aliases and indexed receivers are not supported)"
                    )
            elif attr_name in dangerous_attrs:
                raise CodeValidationError(
                    f"Blocked attribute access '{attr_name}' at line {node.lineno}"
                )


def _check_import(module_name: str, lineno: int, code: str) -> None:
    """
    Check if an import is allowed.
    
    Args:
        module_name: Name of module being imported
        lineno: Line number of import
        code: Full code string
        
    Raises:
        CodeValidationError: If import is blocked
    """
    # Get base module name (e.g., 'os.path' -> 'os')
    base_module = module_name.split('.')[0]
    
    # Check if blocked
    if base_module in BLOCKED_IMPORTS:
        raise CodeValidationError(
            f"Blocked import '{module_name}' at line {lineno}\n"
            f"Only Blender-related modules are allowed"
        )
    
    # Check if explicitly allowed
    if base_module in ALLOWED_IMPORTS or module_name in ALLOWED_IMPORTS:
        return
    
    # For other imports, be restrictive
    if not module_name.startswith('bpy'):
        raise CodeValidationError(
            f"Import '{module_name}' at line {lineno} is not in the allowed list.\n"
            f"Only bpy, math, mathutils, bmesh and related modules are allowed."
        )


# ============================================================================
# Code Execution
# ============================================================================

def execute_code(code: str, context: Any) -> None:
    """
    Safely execute validated Blender Python code.
    
    Args:
        code: Python code string to execute
        context: Blender context object
        
    Raises:
        CodeValidationError: If code validation fails
        CodeExecutionError: If code execution fails
    """
    # Validate code first
    validate_code(code)
    
    # Create safe execution namespace
    namespace = _create_safe_namespace(context)
    
    # Execute code
    try:
        if config.get_debug():
            print(f"[DEBUG] Executing code...")
        
        exec(code, namespace)
        
        if config.get_debug():
            print(f"[DEBUG] Execution completed successfully")
    
    except CodeValidationError:
        # Re-raise validation errors
        raise
    
    except Exception as e:
        # Wrap execution errors
        error_msg = f"{type(e).__name__}: {str(e)}"
        
        # Try to get line number from traceback
        import sys
        import traceback
        tb = sys.exc_info()[2]
        
        if tb:
            # Get the last frame from our executed code
            frames = traceback.extract_tb(tb)
            if frames:
                last_frame = frames[-1]
                if last_frame.filename == '<string>':
                    error_msg = f"Line {last_frame.lineno}: {error_msg}"
        
        if config.get_debug():
            print(f"[DEBUG] Execution failed: {error_msg}")
            traceback.print_exc()
        
        raise CodeExecutionError(error_msg)


def _create_safe_namespace(context: Any) -> Dict[str, Any]:
    """
    Create a safe execution namespace with only allowed modules and functions.
    
    Args:
        context: Blender context object
        
    Returns:
        Dictionary containing safe namespace
    """
    # Start with minimal namespace
    namespace = {
        '__name__': '__blender_llm__',
        '__doc__': None,
        '__package__': None,
        '__builtins__': _create_safe_builtins(),
    }
    
    # Add Blender modules
    namespace['bpy'] = bpy
    namespace['C'] = context
    
    # Add mathutils if available
    try:
        import mathutils
        namespace['mathutils'] = mathutils
    except ImportError:
        pass
    
    # Add bmesh if available
    try:
        import bmesh
        namespace['bmesh'] = bmesh
    except ImportError:
        pass
    
    # Add math module (safe)
    import math
    namespace['math'] = math
    
    return namespace


def _create_safe_builtins() -> Dict[str, Any]:
    """
    Create a restricted builtins dictionary with dangerous functions removed.
    
    Returns:
        Dictionary containing safe built-in functions
    """
    import builtins
    
    # Start with full builtins
    safe_builtins = {}
    
    # Copy all builtins except blocked ones
    for name in dir(builtins):
        if name not in BLOCKED_BUILTINS:
            safe_builtins[name] = getattr(builtins, name)
    
    # Provide a restricted __import__ that only allows safe modules
    def safe_import(name, globals=None, locals=None, fromlist=(), level=0):
        """Restricted import that only allows whitelisted modules"""
        # Get base module name
        base_module = name.split('.')[0]
        
        # Check if allowed
        if base_module in ALLOWED_IMPORTS or name in ALLOWED_IMPORTS:
            return builtins.__import__(name, globals, locals, fromlist, level)
        
        # Block everything else
        raise ImportError(f"Import of '{name}' is not allowed. Only bpy, mathutils, bmesh, and math are permitted.")
    
    safe_builtins['__import__'] = safe_import
    
    return safe_builtins


# ============================================================================
# Utility Functions
# ============================================================================

def test_executor_security() -> None:
    """
    Test the executor security with various malicious code samples.
    Only runs in debug mode.
    """
    if not config.get_debug():
        return
    
    print("\n" + "=" * 70)
    print("TESTING EXECUTOR SECURITY")
    print("=" * 70)
    
    # Create mock context
    class MockContext:
        pass
    
    mock_context = MockContext()
    
    # Test cases
    test_cases = [
        ("import os", "Should block OS import"),
        ("import sys", "Should block sys import"),
        ("__import__('os')", "Should block __import__"),
        ("eval('1+1')", "Should block eval"),
        ("open('/etc/passwd')", "Should block open"),
        ("import bpy\nbpy.ops.mesh.primitive_cube_add()", "Should allow bpy operations"),
    ]
    
    for code, description in test_cases:
        print(f"\nTest: {description}")
        print(f"Code: {code}")
        try:
            execute_code(code, mock_context)
            print("Result: ✗ ALLOWED (SECURITY ISSUE!)")
        except (CodeValidationError, CodeExecutionError) as e:
            print(f"Result: ✓ BLOCKED - {str(e)[:60]}")
        except Exception as e:
            print(f"Result: ? ERROR - {str(e)[:60]}")
    
    print("\n" + "=" * 70 + "\n")
